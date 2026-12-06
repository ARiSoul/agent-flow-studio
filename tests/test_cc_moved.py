"""A studio flow moved to Claude Code (`moved_to`) is a marker, never live: the Board shows the
skill's card instead, no run starts it (editor, queue, CLI loaders, subflow nodes), and its
schedules stop and say so. A saved run of it can still be opened. No real model is called."""
import asyncio
import copy
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_flow_studio import engine as engine_mod
from agent_flow_studio import schedules as sch
from agent_flow_studio import workspaces
from agent_flow_studio.builder import FlowError
from agent_flow_studio.builder.compile import load_flow, load_graph, load_spec
from agent_flow_studio.editor.runner import Runner
from agent_flow_studio.editor.server import create_app

sys.path.insert(0, str(Path(__file__).parent))  # the fake SDK helpers of the engine tests
from test_engine import agent_query, types, write_flow
from test_handoff import ANALYSIS
from test_schedules import _state, _tick
from test_subflow import CHILD, PARENT

H = {"X-Flow-Editor": "1"}
MOVED = "app/.claude/skills/analysis"


def _moved(base: Path, data: dict) -> None:
    write_flow(base, {**copy.deepcopy(data), "moved_to": MOVED})


def _codes(e: FlowError) -> set[str]:
    return {getattr(m, "code", None) for m in e.msgs}


def test_loaders_refuse_a_moved_flow_but_a_saved_run_can_be_shown(tmp_path):
    base = tmp_path / "flows"
    _moved(base, ANALYSIS)
    for load in (load_flow, load_graph):
        with pytest.raises(FlowError) as e:
            load("analysis", base=base)
        assert _codes(e.value) == {"cc.moved_run"} and MOVED in str(e.value)
    assert load_graph("analysis", base=base, allow_moved=True).spec.moved_to == MOVED
    assert load_spec("analysis", base=base)[0].moved_to == MOVED  # the editor can still read it


def test_board_and_runs_skip_a_moved_flow(tmp_path):
    flows = tmp_path / "flows"
    write_flow(flows, copy.deepcopy(CHILD) | {"name": "kept"})
    _moved(flows, ANALYSIS)
    c = TestClient(create_app(flows, allowed_hosts=["testserver"]))
    assert [f["name"] for f in c.get("/api/board").json()["flows"]] == ["kept"]
    r = c.post("/api/runs", json={"flow": "analysis", "inputs": {"feature": "x"}}, headers=H)
    assert r.status_code == 400 and "moved to Claude Code" in r.text
    assert not c.get("/api/runs").json()


def test_runner_and_queue_refuse_a_moved_flow(tmp_path):
    base = tmp_path / "flows"
    _moved(base, ANALYSIS)
    rn = Runner(base, agent_query({"planner": lambda rid, n: {"plan": "p", "size": 1}}))
    with pytest.raises(FlowError, match="moved to Claude Code"):
        rn.start("analysis", inputs={"feature": "x"})
    rn.holds = lambda: [{"x": 1}]  # type: ignore[method-assign]  # something waits: it would queue
    with pytest.raises(FlowError, match="moved to Claude Code"):
        rn.enqueue("analysis", inputs={"feature": "x"})
    assert not rn.runs and not rn.queued


def test_a_subflow_that_moved_is_refused(tmp_path):
    base = tmp_path / "flows"
    _moved(base, CHILD)
    write_flow(base, copy.deepcopy(PARENT))
    with pytest.raises(FlowError) as e:
        load_graph("feature", base=base)
    assert "compile.subflow_moved" in _codes(e.value)


def test_a_subflow_that_moved_during_the_run_fails_its_step(tmp_path, monkeypatch):
    base = tmp_path / "flows"
    write_flow(base, copy.deepcopy(CHILD))
    write_flow(base, copy.deepcopy(PARENT))
    real = engine_mod.load_spec

    def moved_now(name, base=None):  # moved after the parent was compiled
        spec, d = real(name, base)
        return spec.model_copy(update={"moved_to": MOVED}), d
    monkeypatch.setattr(engine_mod, "load_spec", moved_now)
    q = agent_query({"planner": lambda rid, n: {"plan": "p", "size": 1},
                     "coder": lambda rid, n: {"done": True}})
    rn = Runner(base, q)

    async def go():
        r = rn.start("feature", run_id="f1", inputs={"feature": "login"})
        while r.task and not r.task.done():
            await asyncio.sleep(0.01)
        return r
    r = asyncio.run(go())
    assert r.status == "error"
    failed = [e for e in types(r, "agent_done") if e.get("agent") == "analyse"]
    assert failed and failed[0].get("error")
    assert "moved to Claude Code" in str(r.events)


@pytest.fixture
def shop(tmp_path) -> workspaces.Workspace:
    ws = workspaces.create("shop", "local")
    _moved(ws.flows_dir, ANALYSIS)
    return ws


def test_a_schedule_of_a_moved_flow_stops_and_says_so(shop, tmp_path):
    rn = Runner(tmp_path / "flows", agent_query({"planner": lambda rid, n: {"plan": "p", "size": 1}}))
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "login"}})})
    _tick(rn, "2026-03-02 08:00")
    _tick(rn, "2026-03-02 09:00")
    _tick(rn, "2026-03-03 12:00")  # nor are the times it skipped counted as missed
    assert not rn.runs
    st = _state(shop)["plan"]
    assert "last" not in st and "missed" not in st
    with workspaces.using(shop):
        att = rn.schedule_attention()
        (item,) = att["errors"]
        assert item["kind"] == "moved" and item["path"] == MOVED and item["title"] == "Analysis"
        assert att["missed"] == []
        rn.dismiss_schedule("plan", "error")  # only pausing or deleting the schedule ends it
        assert len(rn.schedule_attention()["errors"]) == 1
        # Run once now: refused, with the reason
        out = rn._fire(shop, sch.load_all("shop")["plan"], 0.0, "person")
        assert out["outcome"] == "error" and "moved to Claude Code" in out["message"]
    sch.save_all("shop", {"plan": sch.Schedule(id="plan", flow="analysis", enabled=False, when={
        "kind": "daily", "time": "09:00"}, inputs={"feature": {"value": "login"}})})
    with workspaces.using(shop):
        assert [e for e in rn.schedule_attention()["errors"] if e.get("kind") == "moved"] == []


def test_a_gate_decision_goes_on_when_the_flow_moved_during_the_run(tmp_path, monkeypatch):
    """Decisions are never refused: an orchestrator run waiting at a gate when its flow moved
    still loads the flow to go on (the move only stops new runs)."""
    from types import SimpleNamespace

    from agent_flow_studio.editor.runs import control

    seen: dict = {}

    class Stop(Exception):
        pass

    def fake_load(name, **kw):
        seen.update(kw)
        raise Stop

    monkeypatch.setattr(control, "load_flow", fake_load)
    rn = Runner(tmp_path / "flows", agent_query({}))
    monkeypatch.setattr(rn, "_refresh_policy", lambda run: None)
    run = SimpleNamespace(after=None, engine=None, flow="analysis", session_id="s",
                          base=tmp_path / "flows", workspace="studio", environment=None)
    with pytest.raises(Stop):
        rn._continue_gate(run, {"gate": "g", "label": "G"}, "approve", "")  # type: ignore[arg-type]
    assert seen.get("allow_moved") is True
