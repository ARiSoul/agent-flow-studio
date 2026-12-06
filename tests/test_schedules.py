"""Schedules (stage 1, inside the running studio): the times, the checks, the clock that starts
due runs, missed times that wait for the person, no stacking, inputs from another flow's run,
and the API. The clock is the test's own (`Runner.clock`); no real model is called."""
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from agent_flow_studio import schedules as sch
from agent_flow_studio import workspaces
from agent_flow_studio.editor.runner import Runner
from agent_flow_studio.editor.server import create_app
from agent_flow_studio.messages import MsgError
from agent_flow_studio.tools import io as io_tool

sys.path.insert(0, str(Path(__file__).parent))  # the fake SDK helpers of the engine tests
from test_engine import agent_query, write_flow
from test_handoff import ANALYSIS, IMPL

H = {"X-Flow-Editor": "1"}


def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


def local(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


# --- times ------------------------------------------------------------------------------------
@pytest.mark.parametrize("when, after, expected", [
    ({"kind": "daily", "time": "09:00"}, "2026-03-02 08:59", "2026-03-02 09:00"),
    ({"kind": "daily", "time": "09:00"}, "2026-03-02 09:00", "2026-03-03 09:00"),
    ({"kind": "weekly", "time": "08:30", "days": ["mon", "fri"]}, "2026-03-02 09:00", "2026-03-06 08:30"),
    ({"kind": "weekly", "time": "08:30", "days": ["sun"]}, "2026-03-02 09:00", "2026-03-08 08:30"),
])
def test_next_time(when, after, expected):
    assert local(sch.next_after(sch.When.model_validate(when), ts(after))) == expected


def test_every_counts_from_the_anchor():
    w = sch.When(kind="every", every=15, unit="minutes")
    a = ts("2026-03-02 10:07")
    assert local(sch.next_after(w, a + 1, a)) == "2026-03-02 10:22"
    assert local(sch.next_after(w, a - 100, a)) == "2026-03-02 10:07"
    n, first, _ = sch.due_between(w, a, a + 30 * 86400, a)  # a month: counted, not listed
    assert n == 30 * 96 and local(first) == "2026-03-02 10:22"
    assert sch.due_between(sch.When(kind="daily", time="09:00"), ts("2026-03-01 10:00"),
                           ts("2026-03-04 10:00"))[0] == 3


@pytest.mark.parametrize("when, code", [
    ({"kind": "every", "every": 2, "unit": "minutes"}, "5 minutes between runs"),
    ({"kind": "daily", "time": "24:00"}, "not a time of day"),
    ({"kind": "weekly", "time": "09:00", "days": []}, "at least one day"),
])
def test_bad_times(when, code):
    with pytest.raises(ValueError, match=code):
        sch.When.model_validate(when)


def test_no_secrets_and_whole_sources():
    with pytest.raises(ValueError, match="looks like a secret"):
        sch.Schedule(id="a", flow="f", when={"kind": "daily"},
                     inputs={"k": {"value": "ghp_" + "a1B2c3D4e5" * 3}})
    with pytest.raises(ValueError, match="both the flow and its output"):
        sch.InputSource(flow="x")


def test_saved_per_workspace_on_this_machine(tmp_path):
    s = sch.Schedule(id="daily", flow="analysis", when={"kind": "daily", "time": "07:15"})
    sch.save_all("shop", {"daily": s})
    assert sch.schedules_file("shop").parent == tmp_path / "schedules"  # the conftest safety net
    assert sch.load_all("shop")["daily"].when.time == "07:15"
    assert sch.load_all("other") == {}
    assert sch.run_id("analysis", "daily", ts("2026-03-02 07:15")) == "analysis-sdaily-20260302-0715"
    assert len(sch.run_id("a" * 40, "b" * 40, 0)) <= 40


# --- the clock --------------------------------------------------------------------------------
@pytest.fixture
def shop(tmp_path) -> workspaces.Workspace:
    ws = workspaces.create("shop", "local")
    write_flow(ws.flows_dir, ANALYSIS)
    write_flow(ws.flows_dir, IMPL)
    return ws


def _runner(tmp_path):
    q = agent_query({"planner": lambda rid, n: {"plan": f"# Plan {n}\nDo it.", "size": 3},
                     "coder": lambda rid, n: {"done": True}})
    return Runner(tmp_path / "flows", q)


def _tick(rn: Runner, at: str):
    """One tick of the queue clock at that local time; waits for the runs it started and for
    what their end started (a message after the run is a task made when the run ends: when
    `asyncio.run` returns first, that task is cancelled before it sends)."""
    def busy() -> bool:
        return bool(rn._sched_tasks) or any(r.task and not r.task.done()
                                            for r in rn.runs.values())

    async def go():
        rn.clock = lambda: ts(at)
        rn.tick()
        while busy():  # inputs read by a connector, the start, the run, its message
            await asyncio.sleep(0.01)
    asyncio.run(go())


def _state(ws):
    with workspaces.using(ws):
        return Runner(None).schedule_state()


def test_a_due_time_starts_its_flow(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "login"}})})
    _tick(rn, "2026-03-02 08:00")  # a new schedule counts from now on
    assert not rn.runs
    _tick(rn, "2026-03-02 08:59")
    assert not rn.runs
    _tick(rn, "2026-03-02 09:00")
    (run,) = rn.runs.values()
    assert run.status == "done" and run.input == "analysis-splan-20260302-0900"
    assert run.events[0]["schedule"] == {"id": "plan", "due": ts("2026-03-02 09:00"), "how": "schedule"}
    assert run.summary()["schedule"]["id"] == "plan"
    with workspaces.using(shop):
        assert rn.past_runs("analysis")[0]["schedule"] == "plan"
        assert io_tool.flow_inputs(run.input)["feature"] == "login"
    assert _state(shop)["plan"]["last"]["outcome"] == "started"
    _tick(rn, "2026-03-02 09:00")  # the same time never starts twice
    assert len(rn.runs) == 1


def test_missed_times_wait_for_the_person(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-01 08:00")
    _tick(rn, "2026-03-03 12:00")  # the studio was closed: 01, 02 and 03 at 09:00 passed
    assert not rn.runs  # never run by themselves
    missed = _state(shop)["plan"]["missed"]
    assert missed["count"] == 3 and local(missed["last"]) == "2026-03-03 09:00"
    with workspaces.using(shop):
        (card,) = rn.schedule_attention()["missed"]
        assert card["schedule"] == "plan" and card["count"] == 3
        rn.skip_missed("plan")
        assert rn.schedule_attention()["missed"] == []


def test_a_late_tick_starts_the_newest_time_only(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-01 08:00")
    _tick(rn, "2026-03-02 09:00")  # 01 09:00 was missed, 02 09:00 is due now
    assert len(rn.runs) == 1
    assert _state(shop)["plan"]["missed"]["count"] == 1


def test_run_now_answers_the_missed_times(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-01 08:00")
    _tick(rn, "2026-03-03 12:00")

    async def go():
        with workspaces.using(shop):
            out = await rn.run_schedule_now("plan")
        assert out["outcome"] == "started" and out["how"] == "now"
        for r in rn.runs.values():
            while r.task and not r.task.done():
                await asyncio.sleep(0.01)
    asyncio.run(go())
    assert "missed" not in _state(shop)["plan"]


def test_never_stacks_on_its_own_queued_run(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "every", "every": 10, "unit": "minutes"}, inputs={"feature": {"value": "x"}},
        anchor=ts("2026-03-02 09:00"))})
    rn.queued.append({"id": "q1", "flow": "analysis", "workspace": "shop", "_ws": shop,
                      "_env": None, "_kw": {"schedule": {"id": "plan"}}})
    rn.holds = lambda: [{"kind": "running"}]  # type: ignore[method-assign]  # the queue holds
    _tick(rn, "2026-03-02 08:00")
    for i, at in enumerate(["09:10", "09:20", "09:30"], 1):
        _tick(rn, f"2026-03-02 {at}")
        st = _state(shop)["plan"]
        assert st["last"]["outcome"] == "skipped" and st["skips"] == i
    with workspaces.using(shop):
        assert rn.schedule_attention()["skipping"][0]["skips"] == 3


def test_inputs_from_the_last_run_of_another_flow(shop, tmp_path):
    rn = _runner(tmp_path)

    async def first():
        with workspaces.using(shop):
            r = rn.start("analysis", run_id="a1", inputs={"feature": "login"})
        while r.task and not r.task.done():
            await asyncio.sleep(0.01)
    asyncio.run(first())
    sch.save_all("shop", {"build": sch.Schedule(id="build", flow="impl", when={
        "kind": "daily", "time": "09:00"}, inputs={"plan": {"flow": "analysis",
                                                            "output": "planner.plan"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    run = next(r for r in rn.runs.values() if r.flow == "impl")
    assert run.status == "done"
    with workspaces.using(shop):
        assert io_tool.handoff(run.input)["plan"] == {"flow": "analysis", "run": "a1",
                                                      "agent": "planner", "output": "plan"}
        assert io_tool.flow_inputs(run.input)["plan"].startswith("# Plan")


def test_checks_before_saving(shop, tmp_path):
    rn = _runner(tmp_path)
    with workspaces.using(shop):
        rn.check_schedule(sch.Schedule(id="a", flow="analysis", when={"kind": "daily"},
                                       inputs={"feature": {"value": "x"}}))
        with pytest.raises(MsgError) as e:
            rn.check_schedule(sch.Schedule(id="a", flow="analysis", when={"kind": "daily"},
                                           inputs={"nope": {"value": 1}}))
        assert {m.code for m in e.value.msgs} == {"schedule.input_unknown", "schedule.input_missing"}
        with pytest.raises(MsgError, match="not found"):
            rn.check_schedule(sch.Schedule(id="a", flow="ghost", when={"kind": "daily"}))
    write_flow(shop.flows_dir, {**ANALYSIS, "name": "wild", "autonomy": "auto"})
    with workspaces.using(shop), pytest.raises(MsgError) as e:
        rn.check_schedule(sch.Schedule(id="a", flow="wild", when={"kind": "daily"},
                                       inputs={"feature": {"value": "x"}}))
    assert e.value.msgs[0].code == "schedule.auto_flow"


# --- the API ----------------------------------------------------------------------------------
def test_api(tmp_path):
    flows = tmp_path / "flows"
    write_flow(flows, ANALYSIS)
    c = TestClient(create_app(flows, allowed_hosts=["testserver"]))
    body = {"flow": "analysis", "title": "Morning plan", "when": {"kind": "weekly", "time": "08:00",
                                                                 "days": ["mon"]},
            "inputs": {"feature": {"value": "login"}}}
    r = c.put("/api/schedules/new", json=body, headers=H)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert len(sid) == 4 and r.json()["next"] > 0
    assert [s["id"] for s in c.get("/api/schedules").json()["schedules"]] == [sid]
    assert c.get("/api/schedules?flow=other").json()["schedules"] == []
    r = c.post("/api/schedules/preview", json={"when": {"kind": "daily", "time": "06:00"}}, headers=H)
    assert len(r.json()["times"]) == 5
    r = c.put(f"/api/schedules/{sid}", json={**body, "when": {"kind": "every", "every": 1,
                                                                "unit": "minutes"},
                                              "inputs": {}}, headers=H)
    assert r.status_code == 422
    codes = {p.get("code") for p in r.json()["detail"]["problems"]}
    assert "schedule.every_too_small" in codes
    r = c.put(f"/api/schedules/{sid}", json={**body, "inputs": {}}, headers=H)
    assert [p["code"] for p in r.json()["detail"]["problems"]] == ["schedule.input_missing"]
    assert c.put("/api/schedules/new", json=body).status_code in (400, 403)  # no editor header
    assert c.get("/api/schedules-attention").json() == {"missed": [], "errors": [], "skipping": [],
                                                         "ended": []}
    assert c.post(f"/api/schedules/{sid}/dismiss", json={"what": "x"}, headers=H).status_code == 400
    assert c.post(f"/api/schedules/{sid}/skip-missed", headers=H).json() == {"ok": True}
    assert c.delete(f"/api/schedules/{sid}", headers=H).json() == {"ok": True}
    assert c.delete(f"/api/schedules/{sid}", headers=H).status_code == 404


# --- round 2: errors are told, broken entries are kept, ids never collide, summer time -----------
def test_a_start_that_fails_is_told_and_never_stops_the_others(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {
        "a": sch.Schedule(id="a", flow="impl", when={"kind": "daily", "time": "09:00"},
                          inputs={"plan": {"flow": "analysis", "output": "planner.plan"}}),
        "b": sch.Schedule(id="b", flow="analysis", when={"kind": "daily", "time": "09:00"},
                          inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")  # a: analysis has no finished run yet; b still starts
    st = _state(shop)
    assert st["a"]["last"]["outcome"] == "error" and "no finished run" in st["a"]["last"]["message"]
    assert st["b"]["last"]["outcome"] == "started"
    with workspaces.using(shop):
        (err,) = rn.schedule_attention()["errors"]
        assert err["schedule"] == "a" and err["title"] == "Implementation"
        rn.dismiss_schedule("a", "error")
        assert rn.schedule_attention()["errors"] == []


def test_an_unexpected_error_is_recorded_not_raised(shop, tmp_path, monkeypatch):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"b": sch.Schedule(id="b", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-02 08:00")
    monkeypatch.setattr(rn, "_schedule_inputs", lambda s: (_ for _ in ()).throw(KeyError("boom")))
    _tick(rn, "2026-03-02 09:00")
    assert _state(shop)["b"]["last"]["outcome"] == "error"
    _tick(rn, "2026-03-02 09:01")  # not fired again
    assert not rn.runs


def test_the_end_of_a_scheduled_run_is_kept_until_seen(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"b": sch.Schedule(id="b", flow="analysis", notice="always", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    with workspaces.using(shop):
        (end,) = rn.schedule_attention()["ended"]
        assert end["status"] == "done" and end["input"] == "analysis-sb-20260302-0900"
        rn.dismiss_schedule("b", "ended")
        assert rn.schedule_attention()["ended"] == []


def test_run_ids_never_collide(shop, tmp_path):
    rn = _runner(tmp_path)
    s = sch.Schedule(id="b", flow="analysis", when={"kind": "daily"}, inputs={"feature": {"value": "x"}})
    with workspaces.using(shop):
        first = rn._free_run_id(s, ts("2026-03-02 09:00"))
        io_tool.run_dir(first).mkdir(parents=True)
        assert rn._free_run_id(s, ts("2026-03-02 09:00")) == first + "-2"


def test_broken_entries_stay_in_the_file(tmp_path):
    f = sch.schedules_file("shop")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump({"version": 1, "schedules": {
        "odd": {"flow": "x", "when": {"kind": "monthly"}}}}), encoding="utf-8")
    assert sch.load_all("shop") == {} and "odd" in sch.broken("shop")
    sch.save_all("shop", {"a": sch.Schedule(id="a", flow="f", when={"kind": "daily"})})
    assert set(sch.broken("shop")) == {"odd"} and set(sch.load_all("shop")) == {"a"}
    sch.save_all("shop", {}, drop={"odd"})
    assert sch.broken("shop") == {}


def test_check_refuses_an_unknown_environment(shop, tmp_path):
    rn = _runner(tmp_path)
    with workspaces.using(shop), pytest.raises(MsgError) as e:
        rn.check_schedule(sch.Schedule(id="a", flow="analysis", env="nowhere", when={"kind": "daily"},
                                       inputs={"feature": {"value": "x"}}))
    assert [m.code for m in e.value.msgs] == ["schedule.env_unknown"]


@pytest.mark.skipif(not hasattr(__import__("time"), "tzset"), reason="POSIX only (time.tzset)")
def test_summer_time_in_lisbon(monkeypatch):
    import time as _time
    monkeypatch.setenv("TZ", "Europe/Lisbon")
    _time.tzset()
    try:
        nine = sch.When(kind="daily", time="09:00")
        # across the spring change (29 March 2026, 01:00 → 02:00), 09:00 stays 09:00
        assert local(sch.next_after(nine, ts("2026-03-28 10:00"))) == "2026-03-29 09:00"
        assert local(sch.next_after(nine, ts("2026-03-29 10:00"))) == "2026-03-30 09:00"
        # a time inside the skipped hour runs one hour later that day
        gap = sch.When(kind="daily", time="01:30")
        assert local(sch.next_after(gap, ts("2026-03-29 00:00"))) == "2026-03-29 02:30"
        # the hour that happens twice in autumn (25 October 2026): once
        twice = sch.When(kind="daily", time="01:30")
        a = ts("2026-10-25 00:00")
        assert sch.due_between(twice, a, a + 6 * 3600)[0] == 1
        # every N counts in real time: 2 h after 00:00 across the change is 01:00 (02:00 - 1 h)
        every = sch.When(kind="every", every=2, unit="hours")
        assert local(sch.next_after(every, a + 1, a)) == "2026-10-25 01:00"
    finally:
        monkeypatch.delenv("TZ")
        _time.tzset()


# --- stage 2: cron, inputs read by a connector, desktop notifications ----------------------------
@pytest.mark.parametrize("expr, after, expected", [
    ("0 9 * * mon-fri", "2026-03-06 10:00", ["2026-03-09 09:00", "2026-03-10 09:00"]),  # Fri → Mon
    ("*/20 8-9 * * *", "2026-03-02 07:00", ["2026-03-02 08:00", "2026-03-02 08:20"]),
    ("30 2 1 * *", "2026-03-02 00:00", ["2026-04-01 02:30", "2026-05-01 02:30"]),
    ("0 12 13 * 5", "2026-03-01 00:00", ["2026-03-06 12:00", "2026-03-13 12:00"]),  # 13th or Friday
    ("0 0 * * 0", "2026-03-02 00:00", ["2026-03-08 00:00", "2026-03-15 00:00"]),  # Sunday = 0
    ("0 0 * * 7", "2026-03-02 00:00", ["2026-03-08 00:00", "2026-03-15 00:00"]),  # and 7
])
def test_cron_times(expr, after, expected):
    w = sch.When(kind="cron", cron=expr)
    t, got = ts(after), []
    for _ in expected:
        t = sch.next_after(w, t)
        got.append(local(t))
    assert got == expected


@pytest.mark.parametrize("expr, code", [
    ("* * * * *", "5 minutes between runs"), ("*/3 * * * *", "5 minutes between runs"),
    ("55,58 * * * *", "5 minutes between runs"), ("0 9 * *", "5 fields"),
    ("0 24 * * *", "out of 0"), ("0 0 30 2 *", "never matches"), ("0 9 * * fri-mon", "backwards"),
    ("x 9 * * *", "not a number"), ("58,0 23,0 * * *", "5 minutes between runs"),
])
def test_bad_cron(expr, code):
    with pytest.raises(ValueError, match=code):
        sch.When(kind="cron", cron=expr)


def test_cron_counts_missed_times_without_listing_them():
    w = sch.When(kind="cron", cron="*/5 * * * *")
    a = ts("2026-03-02 00:00")
    assert sch.due_between(w, a, a + 30 * 86400)[0] == sch.CRON_COUNT  # counted up to a limit


SHOP_CONN = {"type": "http_api", "base_url": "https://shop.example.invalid", "auth": {"method": "none"},
             "access": "write", "actions": {
                 "price": {"description": "One product.", "path": "/p/{sku}", "params": {"sku": {}}},
                 "buy": {"description": "Buys.", "access": "write", "method": "POST", "path": "/buy",
                         "body": {"sku": "{sku}"}, "params": {"sku": {}}}}}


def _connector():
    from agent_flow_studio.connections import store
    from agent_flow_studio.connections.model import Connection
    store.save({"shop": Connection.model_validate(SHOP_CONN)})


def test_an_input_read_by_a_connector(shop, tmp_path, monkeypatch):
    from agent_flow_studio.connections import actions
    _connector()
    calls = []

    async def fake_run(name, action, params=None, **kw):
        calls.append((name, action, params))
        return {"status": 200, "body": {"item": {"title": "Kettle", "price": "Now 19.90 EUR"}}}
    monkeypatch.setattr(actions, "run", fake_run)
    rn = _runner(tmp_path)
    s = sch.Schedule(id="r", flow="analysis", when={"kind": "daily", "time": "09:00"}, inputs={
        "feature": {"connector": "shop", "action": "price", "params": {"sku": "K1"},
                    "field": "item.price", "match": "([0-9.]+)"}})
    with workspaces.using(shop):
        rn.check_schedule(s)
    sch.save_all("shop", {"r": s})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    (run,) = rn.runs.values()
    assert calls == [("shop", "price", {"sku": "K1"})]
    with workspaces.using(shop):
        assert io_tool.flow_inputs(run.input)["feature"] == "19.90"
    assert _state(shop)["r"]["last"]["outcome"] == "started"
    lines = [x for f in (tmp_path / "runs").rglob("audit.jsonl")
             for x in f.read_text(encoding="utf-8").splitlines() if "schedule_input" in x]
    assert lines and "K1" not in lines[0]  # names only, never the values


def test_a_connector_read_that_gives_nothing_is_an_error(shop, tmp_path, monkeypatch):
    from agent_flow_studio.connections import actions

    async def fake_run(name, action, params=None, **kw):
        return {"status": 200, "body": {"item": {}}}
    monkeypatch.setattr(actions, "run", fake_run)
    rn = _runner(tmp_path)
    sch.save_all("shop", {"r": sch.Schedule(id="r", flow="analysis", when={"kind": "daily"}, inputs={
        "feature": {"connector": "shop", "action": "price", "params": {"sku": "K1"}, "field": "item.price"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    assert not rn.runs
    last = _state(shop)["r"]["last"]
    assert last["outcome"] == "error" and "no value at item.price" in last["message"]


def test_connector_inputs_are_checked(shop, tmp_path):
    _connector()
    rn = _runner(tmp_path)
    cases = [({"connector": "nope", "action": "price", "field": "x"}, "schedule.connector_unknown"),
             ({"connector": "shop", "action": "nope", "field": "x"}, "schedule.action_unknown"),
             ({"connector": "shop", "action": "buy", "params": {"sku": "1"}, "field": "x"}, "schedule.action_write"),
             ({"connector": "shop", "action": "price", "field": "x"}, "schedule.action_params")]
    for src, code in cases:
        with workspaces.using(shop), pytest.raises(MsgError) as e:
            rn.check_schedule(sch.Schedule(id="a", flow="analysis", when={"kind": "daily"},
                                           inputs={"feature": src}))
        assert [m.code for m in e.value.msgs] == [code], src
    with pytest.raises(ValueError, match="the connector, its action and the field"):
        sch.InputSource(connector="shop", action="price")
    with pytest.raises(ValueError, match="looks like a secret"):
        sch.Schedule(id="a", flow="f", when={"kind": "daily"}, inputs={"x": {
            "connector": "shop", "action": "price", "field": "y", "params": {"t": "ghp_" + "a1B2c3D4e5" * 3}}})


def test_desktop_notifications(shop, tmp_path, monkeypatch):
    from agent_flow_studio import notify
    told = []
    monkeypatch.setattr(notify, "desktop", lambda title, text, **kw: told.append((title, text)) or True)
    rn = _runner(tmp_path)
    sch.save_all("shop", {"a": sch.Schedule(id="a", flow="analysis", title="Prices", desktop=True,
                                            when={"kind": "daily"}, inputs={"feature": {"value": "x"}}),
                          "b": sch.Schedule(id="b", flow="analysis", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-01 08:00")
    _tick(rn, "2026-03-03 12:00")  # missed: only the schedule that asked for it tells the desktop
    assert [t for t, _ in told] == ["Agent Flow Studio · Prices"] and "Missed 3 time(s)" in told[0][1]


def test_the_notification_command_never_runs_the_text_as_code():
    import base64

    from agent_flow_studio import notify
    evil = "'); Remove-Item C:\\ -Recurse; ('"
    cmd = notify.command("T", evil, platform="win32")
    assert cmd and cmd[0] == "powershell.exe"
    script = base64.b64decode(cmd[-1]).decode("utf-16-le")
    assert evil not in script and "FromBase64String" in script



def test_cron_day_fields_like_cron():
    # "*/2" in the day of the month still means any day: Mondays only (not Mondays OR odd days)
    w = sch.When(kind="cron", cron="0 0 */2 * mon")
    t, got = ts("2026-03-02 01:00"), []
    for _ in range(3):
        t = sch.next_after(w, t)
        got.append(local(t))
    assert got == ["2026-03-09 00:00", "2026-03-16 00:00", "2026-03-23 00:00"]


def test_a_pattern_that_may_never_end_is_refused():
    for bad in ["(a+)+", "(\\d+)*x", "(\\w{2})+", "((a+))+", "(a|aa)+", "(x+y)*"]:
        with pytest.raises(ValueError, match="can take for ever"):
            sch.InputSource(connector="c", action="a", field="f", match=bad)
    for ok in ["([0-9.]+)", "EUR ([0-9]+)", "([a+]+)", "(\\d+)\\s*€", "^(.*)$"]:
        sch.InputSource(connector="c", action="a", field="f", match=ok)


def test_a_read_that_never_answers_is_an_error(monkeypatch):
    from agent_flow_studio.connections import actions
    from agent_flow_studio.editor.runs import scheduling

    async def slow(*a, **k):
        await asyncio.sleep(10)
    monkeypatch.setattr(actions, "run", slow)
    monkeypatch.setattr(scheduling, "READ_TIMEOUT", 0.05)
    src = sch.InputSource(connector="c", action="a", field="f")
    r = asyncio.run(scheduling.try_read(src))
    assert r["ok"] is False and r["reason"] == "failed" and "no answer" in r["error"]


def test_read_failures_are_explained_and_masked(monkeypatch):
    from agent_flow_studio.connections import actions
    from agent_flow_studio.editor.runs import scheduling

    async def page(*a, **k):
        return {"status": 200, "body": {"item": {"price": "Call 912 345 678 or ann@shop.example"},
                                        "rows": [{"sku": 1, "name": "x"}], "total": 3}}
    monkeypatch.setattr(actions, "run", page)
    r = asyncio.run(scheduling.try_read(sch.InputSource(connector="c", action="a", field="nope")))
    assert r["reason"] == "no_value" and r["paths"] == ["item.price", "rows[].sku", "rows[].name", "total"]
    r = asyncio.run(scheduling.try_read(sch.InputSource(connector="c", action="a", field="item.price",
                                                        match="EUR ([0-9]+)")))
    assert r["reason"] == "no_match" and "ann@" not in r["text"] and "912 345 678" not in r["text"]

    async def boom(*a, **k):
        raise RuntimeError("token=abcdefghijklmnop leaked")
    monkeypatch.setattr(actions, "run", boom)
    r = asyncio.run(scheduling.try_read(sch.InputSource(connector="c", action="a", field="x")))
    assert "abcdefghijklmnop" not in r["error"]


def test_the_same_desktop_notice_at_most_once_an_hour(shop, tmp_path, monkeypatch):
    from agent_flow_studio import notify
    told = []
    monkeypatch.setattr(notify, "desktop", lambda title, text, **kw: told.append(text) or True)
    rn = _runner(tmp_path)
    s = sch.Schedule(id="a", flow="analysis", desktop=True, when={"kind": "daily"}, inputs={})
    rn._tell_desktop(shop, s, "error", "x")
    rn._tell_desktop(shop, s, "error", "y")
    assert told == ["It did not start. Open the studio to see why."]  # once, and never the reason



# --- stage 3: with the studio closed (Windows Task Scheduler), the pre-approved message ----------
def test_task_xml_for_each_rule():
    from agent_flow_studio import system_tasks as st
    cases = [({"kind": "daily", "time": "09:00"}, [("CalendarTrigger", "09:00", "", "1", (), ())]),
             ({"kind": "weekly", "time": "08:30", "days": ["mon", "fri"]},
              [("CalendarTrigger", "08:30", "", "", ("Friday", "Monday"), ())]),
             ({"kind": "cron", "cron": "30 7 1,15 * *"}, [("CalendarTrigger", "07:30", "", "", (), ("1", "15"))])]
    for when, trig in cases:
        s = sch.Schedule(id="ab12", flow="parallel", when=when)
        sig = st.signature(st.task_xml(s, "studio"))
        assert list(sig[0]) == trig
        assert sig[2] == "-m agent_flow_studio.scheduled --schedule ab12 --workspace studio"
    every = sch.Schedule(id="ab12", flow="p", when={"kind": "every", "every": 15, "unit": "minutes"})
    assert st.signature(st.task_xml(every, "studio"))[0][0][2] == "PT15M"
    with pytest.raises(ValueError, match="too detailed"):
        st.triggers(sch.When(kind="cron", cron="*/5 * * * *"), 0)
    with pytest.raises(ValueError, match="characters a task name cannot have"):
        st.task_name("bad name; del", "ab12")


def test_task_text_is_escaped():
    from agent_flow_studio import system_tasks as st
    s = sch.Schedule(id="ab12", flow="p", title="A <b>&</b> 'x'", when={"kind": "daily"})
    xml = st.task_xml(s, "studio")
    assert "<b>" not in xml and "&lt;b&gt;" in xml
    st.signature(xml)  # it parses


def test_register_and_status_with_a_fake_task_scheduler(monkeypatch):
    from agent_flow_studio import system_tasks as st
    monkeypatch.setenv("AFS_SYSTEM_TASKS_OFF", "0")
    monkeypatch.setattr(st, "_windows", lambda: True)
    tasks: dict[str, str] = {}

    def fake(args):
        if args[0] == "/Create":
            tasks[args[2]] = Path(args[4]).read_text(encoding="utf-16")
            return 0, "SUCCESS"
        if args[0] == "/Query":
            return (0, tasks[args[2]]) if args[2] in tasks else (1, "ERROR: cannot find")
        if args[0] == "/Delete":
            return (0, "ok") if tasks.pop(args[2], None) else (1, "ERROR: cannot find")
        return 1, "?"
    monkeypatch.setattr(st, "_schtasks", fake)
    s = sch.Schedule(id="ab12", flow="p", mode="system", when={"kind": "daily", "time": "09:00"})
    assert st.status(s, "studio") == "missing"
    st.register(s, "studio")
    assert st.status(s, "studio") == "registered"
    later = s.model_copy(update={"when": sch.When(kind="daily", time="10:00")})
    assert st.status(later, "studio") == "changed"  # the task no longer says what the schedule says
    st.unregister("studio", "ab12")
    st.unregister("studio", "ab12")  # nothing to delete: fine
    assert st.status(s, "studio") == "missing"


def test_tests_never_touch_the_task_scheduler():
    from agent_flow_studio import system_tasks as st
    assert not st.available()
    with pytest.raises(ValueError, match="Windows Task Scheduler"):
        st.register(sch.Schedule(id="ab12", flow="p", mode="system", when={"kind": "daily"}), "studio")


def test_a_system_schedule_is_never_started_by_the_studio(shop, tmp_path):
    rn = _runner(tmp_path)
    sch.save_all("shop", {"w": sch.Schedule(id="w", flow="analysis", mode="system", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "x"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    assert not rn.runs  # Windows starts it
    _tick(rn, "2026-03-02 09:20")  # 20 minutes later and the task never ran: missed
    assert _state(shop)["w"]["missed"]["count"] == 1


def test_a_headless_run_denies_writes(shop, tmp_path):
    from agent_flow_studio.editor.runs import control  # noqa: F401 — the approver lives there
    rn = _runner(tmp_path)
    rn.headless = True

    class Req:
        id, agent, tool, environment, summary = "1", "coder", "workspace.write", "dev", "write x"

    async def go():
        with workspaces.using(shop):
            r = rn.start("analysis", run_id="h1", inputs={"feature": "x"})
        ok, why = await rn._approver(r)(Req())
        while r.task and not r.task.done():
            await asyncio.sleep(0.01)
        return ok, why
    ok, why = asyncio.run(go())
    assert ok is False and "nobody to approve" in why


def test_the_scheduled_command(shop, tmp_path, monkeypatch):
    from agent_flow_studio import scheduled
    sch.save_all("shop", {"w": sch.Schedule(id="w", flow="analysis", mode="system", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}}),
                          "s": sch.Schedule(id="s", flow="analysis", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}})})
    assert scheduled.main(["--schedule", "s", "--workspace", "shop"]) == 3  # a studio schedule
    assert scheduled.main(["--schedule", "nope", "--workspace", "shop"]) == 3
    handed = []
    sch.mark_studio("http://127.0.0.1:8799/")
    monkeypatch.setattr(scheduled, "_hand_to_studio", lambda url, ws, sid: handed.append((url, ws, sid)) or 0)
    assert scheduled.main(["--schedule", "w", "--workspace", "shop"]) == 0
    assert handed == [("http://127.0.0.1:8799/", "shop", "w")]  # the open studio runs it
    sch.mark_studio(None)
    assert sch.studio_url() is None


def test_the_message_after_a_run_is_sent_only_when_approved(shop, tmp_path, monkeypatch):
    from agent_flow_studio.connections import actions, store
    from agent_flow_studio.connections.model import Connection
    store.save({"chat": Connection.model_validate({
        "type": "http_api", "base_url": "https://chat.example.invalid", "auth": {"method": "none"},
        "access": "write", "actions": {"post": {"description": "Posts.", "access": "write", "method": "POST",
                                                "path": "/m", "body": {"text": "{text}"},
                                                "params": {"text": {}}}}})})
    sent = []

    async def fake_run(name, action, params=None, **kw):
        sent.append((name, action, params))
        return {"status": 200, "body": {}}
    monkeypatch.setattr(actions, "run", fake_run)
    n = sch.NoticeAction(connector="chat", action="post", on="always",
                         params={"text": "{title}: {status} ({run})"})
    rn = _runner(tmp_path)
    with workspaces.using(shop):
        rn.check_schedule(sch.Schedule(id="m", flow="analysis", when={"kind": "daily"},
                                       inputs={"feature": {"value": "x"}}, notice_action=n))
    # not approved (written by hand): nothing goes, the schedule says so
    sch.save_all("shop", {"m": sch.Schedule(id="m", flow="analysis", title="Prices", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}}, notice_action=n)})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    assert sent == [] and _state(shop)["m"]["notice"]["ok"] is False
    with workspaces.using(shop):
        assert rn.schedule_attention()["errors"][0]["kind"] == "notice"
    # approved by the studio: it goes, with the texts filled in
    with workspaces.using(shop):
        ok = n.model_copy(update={"approval": sch.approval_of(n, "m", "shop")})
    sch.save_all("shop", {"m": sch.Schedule(id="m", flow="analysis", title="Prices", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}}, notice_action=ok)})
    _tick(rn, "2026-03-03 09:00")
    assert sent == [("chat", "post", {"text": "Prices: done (analysis-sm-20260303-0900)"})]
    # a text changed by hand afterwards: no longer approved
    changed = ok.model_copy(update={"params": {"text": "{title}: {status} — please call me"}})
    with workspaces.using(shop):
        assert sch.is_approved(ok, "m", "shop")
        assert not sch.is_approved(changed, "m", "shop")
        assert not sch.is_approved(ok, "other", "shop")  # copied to another schedule
        # the connector's action now writes somewhere else: the approval no longer holds
        from agent_flow_studio.connections.model import Connection as Conn
        c = store.load()["chat"].model_dump(mode="json")
        c["actions"]["post"]["path"] = "/everyone"
        store.save({"chat": Conn.model_validate(c)})
        assert not sch.is_approved(ok, "m", "shop")


def test_the_approval_survives_saves_and_drops_on_change(tmp_path):
    from agent_flow_studio import schedules as s2
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    write_flow(tmp_path / "flows", ANALYSIS)
    from agent_flow_studio.connections import store
    from agent_flow_studio.connections.model import Connection
    store.save({"chat": Connection.model_validate({
        "type": "http_api", "base_url": "https://chat.example.invalid", "auth": {"method": "none"},
        "access": "write", "actions": {"post": {"description": "Posts.", "access": "write", "method": "POST",
                                                "path": "/m", "body": {"text": "{text}"}, "params": {"text": {}}}}})})
    body = {"flow": "analysis", "when": {"kind": "daily"}, "inputs": {"feature": {"value": "x"}},
            "notice_action": {"connector": "chat", "action": "post", "params": {"text": "{title} {status}"},
                              "approval": "forged"}}
    r = c.put("/api/schedules/new", json=body, headers=H).json()
    assert r["notice_approved"] is False and "approval" not in r["notice_action"]  # never from the page
    sid = r["id"]
    r = c.put(f"/api/schedules/{sid}", json={**body, "approve_notice": True}, headers=H).json()
    assert r["notice_approved"] is True
    r = c.put(f"/api/schedules/{sid}", json={**body, "title": "renamed"}, headers=H).json()
    assert r["notice_approved"] is True  # the message did not change
    body["notice_action"]["params"] = {"text": "{title} changed"}
    r = c.put(f"/api/schedules/{sid}", json=body, headers=H).json()
    assert r["notice_approved"] is False
    assert s2.load_all("studio")[sid].notice_action.approval is None


def test_toast_language_and_link():
    from agent_flow_studio import notify
    cmd = notify.command("T", "x", platform="win32", link="http://127.0.0.1:8765/#flow=a&run=b")
    import base64
    script = base64.b64decode(cmd[-1]).decode("utf-16-le")
    assert "launch='$link'" in script and "127.0.0.1" not in script  # the link goes as base64
    bad = notify.command("T", "x", platform="win32", link="https://evil.example/")
    assert base64.b64encode(b"").decode() in base64.b64decode(bad[-1]).decode("utf-16-le")
    assert set(notify.TEXTS) == {"en", "pt", "es"} and all(set(v) == set(notify.TEXTS["en"]) for v in notify.TEXTS.values())



def test_a_headless_run_holds_the_studio(tmp_path):
    rn = _runner(tmp_path)
    assert rn.holds() == []
    sch.headless_file().parent.mkdir(parents=True, exist_ok=True)
    sch.headless_file().write_text("123-1", encoding="utf-8")
    assert [h["label"] for h in rn.holds()] == ["headless"]
    with pytest.raises(Exception, match="studio closed"):
        rn.start("pipeline")
    import os
    old = time.time() - 600
    os.utime(sch.headless_file(), (old, old))  # its process died
    assert rn.holds() == []


def test_the_headless_lock_lets_one_in(tmp_path, monkeypatch):
    import os

    from agent_flow_studio import scheduled
    monkeypatch.setattr(scheduled, "POLL", 0.01)
    monkeypatch.setattr(scheduled, "LOCK_WAIT", 0.2)
    a = scheduled._take_lock()
    assert a and scheduled._take_lock() is None  # busy: the second waits, then gives up
    old = time.time() - 600
    os.utime(sch.headless_file(), (old, old))
    b = scheduled._take_lock()  # a dead holder's lock is taken over
    assert b and b != a
    scheduled._release(a)  # the old holder never removes the new lock
    assert sch.headless_file().read_text(encoding="utf-8") == b
    scheduled._release(b)
    assert not sch.headless_file().exists()


def test_a_failure_of_the_command_is_recorded(shop, monkeypatch):
    from agent_flow_studio import scheduled
    sch.save_all("shop", {"w": sch.Schedule(id="w", flow="analysis", mode="system", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}})})

    def boom(*a, **k):
        raise RuntimeError("token=abcdefghijklmnop broken")
    monkeypatch.setattr(scheduled, "_take_lock", boom)
    assert scheduled.main(["--schedule", "w", "--workspace", "shop"]) == 1
    last = _state(shop)["w"]["last"]
    assert last["outcome"] == "error" and "abcdefghijklmnop" not in last["message"]
    with workspaces.using(shop):  # the runs folder of the tests (scheduled.settings)
        log = sch.state_file(workspaces.scoped(scheduled.settings.runs_dir)).with_name("w.log")
    assert "RuntimeError" in log.read_text(encoding="utf-8")


GATED = {"version": 1, "name": "gated", "title": "Gated", "execution": "graph",
         "inputs": {"feature": {"type": "text"}}, "start": "planner",
         "agents": {"planner": {"description": "Plans.", "prompt": "Plan it.",
                                "outputs": {"plan": {"type": "markdown"}, "size": {"type": "integer"}}}},
         "gates": {"check": {"kind": "human", "label": "Check the plan"}},
         "edges": [{"from": "planner", "to": "check"}]}


def test_a_headless_run_stops_at_a_human_gate_and_waits_for_the_person(shop, tmp_path, monkeypatch):
    from agent_flow_studio import scheduled
    from agent_flow_studio.builder import compile as compile_mod
    write_flow(shop.flows_dir, GATED)
    sch.save_all("shop", {"g": sch.Schedule(id="g", flow="gated", mode="system", when={"kind": "daily"},
                                            inputs={"feature": {"value": "x"}})})
    q = agent_query({"planner": lambda rid, n: {"plan": "# Plan", "size": 1}})
    import agent_flow_studio.editor.runner as runner_mod
    monkeypatch.setattr(runner_mod, "query", q)
    real = runner_mod.Runner
    monkeypatch.setattr(runner_mod, "Runner", lambda base, **k: real(base, query_fn=q))
    monkeypatch.setattr(compile_mod, "flows_dir", lambda: tmp_path / "flows")
    assert scheduled.main(["--schedule", "g", "--workspace", "shop"]) == 0  # it ends: no one waits here
    rn = _runner(tmp_path)  # the studio, opened later
    with workspaces.using(shop):
        (w,) = [x for x in rn.waiting() if x["flow"] == "gated"]
        assert w["kind"] == "gate" and w["label"] == "Check the plan"


def test_a_missing_windows_task_needs_the_person(shop, tmp_path, monkeypatch):
    from agent_flow_studio import system_tasks as st
    rn = _runner(tmp_path)
    sch.save_all("shop", {"w": sch.Schedule(id="w", flow="analysis", mode="system", title="Nightly",
                                            when={"kind": "daily"}, inputs={"feature": {"value": "x"}})})
    seen = {"status": "registered"}
    monkeypatch.setattr(st, "status", lambda s, ws: seen["status"])
    with workspaces.using(shop):
        assert rn.schedule_attention()["errors"] == []
        seen["status"] = "missing"
        rn._task_seen.clear()  # asked again (it is cached a minute)
        (e,) = rn.schedule_attention()["errors"]
        assert e["kind"] == "task" and e["title"] == "Nightly" and e["message"] == "missing"
