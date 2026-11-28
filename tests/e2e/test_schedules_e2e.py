"""Schedules in a real browser: a schedule made from the run form, a due time that starts a run
tagged "scheduled", missed times that wait for the person (Run now / Skip, in the Run panel and
on the Board), and a flow with auto autonomy refused. The studio's clock is the test's own; the
schedules file is temporary (tests/conftest.py)."""
from __future__ import annotations

import re
import time

import pytest
import yaml

from agent_flow_studio.editor import server as server_mod

from .conftest import STATE

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e
H = {"X-Flow-Editor": "1"}
DAY = 86400


@pytest.fixture(autouse=True)
def fast_clock(monkeypatch):
    """The queue clock ticks every 0.2 s (the server reads it when it starts)."""
    monkeypatch.setattr(server_mod, "QUEUE_TICK", 0.2)


def at(t: float) -> None:
    """The studio's schedules now see this time."""
    STATE["runner"].clock = lambda: t


def checked(sid: str, timeout: float = 5) -> None:
    """Waits until the clock has seen the schedule once (from then on, its times count)."""
    from agent_flow_studio import workspaces
    end = time.time() + timeout
    while time.time() < end:
        with workspaces.using(workspaces.STUDIO_WS):
            if STATE["runner"].schedule_state().get(sid, {}).get("checked"):
                return
        time.sleep(0.1)
    pytest.fail(f"the clock never saw the schedule {sid}")


def missed(page, sid: str, timeout: float = 5) -> None:
    """Waits until the clock has recorded the missed times, then tells the page to look again
    (it would on its own within 15 s)."""
    from agent_flow_studio import workspaces
    end = time.time() + timeout
    while time.time() < end:
        with workspaces.using(workspaces.STUDIO_WS):
            if STATE["runner"].schedule_state().get(sid, {}).get("missed"):
                break
        time.sleep(0.1)
    else:
        pytest.fail(f"no missed times for {sid}")
    page.evaluate("window.dispatchEvent(new Event('afs:schedules-changed'))")


def make(page, studio, **body) -> dict:
    r = page.request.put(f"{studio}/api/schedules/new", headers=H, data={
        "flow": "parallel", "when": {"kind": "daily", "time": "09:00"},
        "inputs": {"topic": {"value": "agents"}}, **body})
    assert r.ok, r.text()
    return r.json()


def test_a_schedule_made_from_the_run_form(page, studio):
    page.get_by_role("button", name="Run flow").click()
    page.get_by_role("textbox", name="Topic *").fill("weekly agents")
    page.get_by_role("button", name="⏱ Schedule…").click()
    win = page.get_by_role("dialog", name="Schedules")
    expect(win.get_by_role("combobox", name="Flow")).to_have_value("parallel")
    expect(win.get_by_role("textbox", name="Topic *")).to_have_value("weekly agents")  # the form's values
    win.get_by_role("radio", name="On days").click()
    days = win.get_by_role("group", name="Days of the week")
    for d in ("Sat", "Sun"):
        expect(days.get_by_role("button", name=d)).to_have_attribute("aria-pressed", "false")
    days.get_by_role("button", name="Fri").click()  # weekdays without Friday
    win.get_by_role("textbox", name="Name (optional)").fill("Morning research")
    expect(win).to_contain_text("Mon, Tue, Wed, Thu at 9:00 AM")
    win.get_by_role("button", name="Save schedule").click()
    row = win.get_by_role("button", name=re.compile("^Morning research"))
    expect(row).to_contain_text("On")
    expect(win.get_by_role("group", name="State of the schedule")).to_contain_text("Next run")
    page.keyboard.press("Escape")
    expect(win).to_be_hidden()
    # Flow properties tells it in one line
    saved = page.request.get(f"{studio}/api/schedules").json()["schedules"]
    assert saved[0]["inputs"] == {"topic": {"value": "weekly agents"}}  # depth: the flow's default
    assert saved[0]["when"]["days"] == ["mon", "tue", "wed", "thu"]
    assert page.errors == []


def test_a_due_time_starts_a_run_tagged_scheduled(page, studio):
    s = make(page, studio, title="Daily research")
    checked(s["id"])
    at(s["next"])  # the time comes
    page.get_by_role("button", name="Run flow").click()
    view = page.locator("#rp-view-setup")
    expect(view).to_be_visible()
    # the run starts by itself (the flow then waits at its human gate)
    history = page.get_by_role("tab", name=re.compile("History"))
    deadline = time.time() + 10
    while time.time() < deadline and not page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"]:
        time.sleep(0.2)
    runs = page.request.get(f"{studio}/api/flows/parallel/runs?by=schedule").json()["runs"]
    assert runs and runs[0]["schedule"] == s["id"], runs
    assert page.request.get(f"{studio}/api/flows/parallel/runs?by=person").json()["runs"] == []
    history.click()
    expect(page.locator(".rp-history")).to_contain_text("⏱ scheduled")
    state = page.request.get(f"{studio}/api/schedules").json()["schedules"][0]
    assert state["last"]["outcome"] == "started"
    assert page.errors == []


def test_missed_times_wait_for_the_person(page, studio):
    s = make(page, studio, title="Daily research")
    checked(s["id"])
    at(s["next"] + 2 * DAY + 3600)  # the studio "was closed" for three of its times
    page.get_by_role("button", name="Run flow").click()
    missed(page, s["id"])
    card = page.get_by_role("group", name="Missed: Daily research")
    expect(card).to_be_visible(timeout=20_000)
    expect(card).to_contain_text("3 times")
    expect(card).to_contain_text("The studio was closed at these 3 times")
    assert page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"] == []  # never by itself
    card.get_by_role("button", name="Skip all 3").click()
    expect(card).to_be_hidden()
    assert page.request.get(f"{studio}/api/schedules-attention").json()["missed"] == []
    assert page.errors == []


def test_missed_times_on_the_board_and_run_now(page, studio):
    s = make(page, studio, title="Daily research")
    checked(s["id"])
    at(s["next"] + DAY + 3600)
    page.get_by_role("button", name="Board").click()
    missed(page, s["id"])
    row = page.locator(".board-item.sched-missed")
    expect(row).to_contain_text("Missed: Daily research", timeout=20_000)
    expect(page.locator(".board-card", has_text="Parallel research")).to_contain_text("⏱ Daily at 9:00 AM")
    row.get_by_role("button", name="Run once now: Daily research").click()
    expect(row).to_be_hidden()
    deadline = time.time() + 10
    while time.time() < deadline and not page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"]:
        time.sleep(0.2)
    run = page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"][0]
    assert run["schedule"] == s["id"]
    assert re.fullmatch(rf"parallel-s{s['id']}-\d{{8}}-\d{{4}}", run["input"]), run["input"]
    assert page.errors == []


def test_a_flow_with_auto_autonomy_is_refused(page, studio, tmp_path):
    flow = yaml.safe_load((tmp_path / "flows" / "dev" / "flow.yaml").read_text(encoding="utf-8"))
    (tmp_path / "flows" / "dev" / "flow.yaml").write_text(
        yaml.safe_dump({**flow, "autonomy": "auto"}, sort_keys=False), encoding="utf-8")
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Schedules…").click()
    win = page.get_by_role("dialog", name="Schedules")
    win.get_by_role("combobox", name="Flow").select_option("dev")
    win.get_by_role("textbox", name="Task *").fill("tidy the code")
    win.get_by_role("button", name="Save schedule").click()
    expect(win.get_by_role("alert")).to_contain_text("writes without asking")
    expect(win.get_by_role("button", name="Open Flow properties")).to_be_visible()
    assert page.request.get(f"{studio}/api/schedules").json()["schedules"] == []
    assert page.errors == []


# --- stage 2: cron, an input read with a connector, the desktop notification ----------------------
SHOP = {"type": "http_api", "base_url": "https://shop.example.invalid", "auth": {"method": "none"},
        "actions": {"price": {"description": "One product's page.", "path": "/p/{sku}",
                              "params": {"sku": {"description": "The product code."}}}}}


def test_a_cron_schedule(page, studio):
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Schedules…").click()
    win = page.get_by_role("dialog", name="Schedules")
    win.get_by_role("textbox", name="Topic *").fill("agents")
    win.get_by_role("radio", name="Cron").click()
    cron = win.get_by_role("textbox", name="Cron expression")
    cron.fill("* * * * *")
    win.get_by_role("button", name="Save schedule").click()
    expect(win.locator(".field-err", has_text="At least 5 minutes between runs")).to_be_visible()
    expect(cron).to_have_attribute("aria-invalid", "true")
    win.get_by_role("button", name=re.compile(re.escape("0 9 * * 1-5"))).click()
    expect(cron).to_have_value("0 9 * * 1-5")
    win.get_by_role("button", name="Save schedule").click()
    expect(win.get_by_role("button", name=re.compile("^Parallel research"))).to_contain_text("Weekdays at 9:00 AM")
    saved = page.request.get(f"{studio}/api/schedules").json()["schedules"][0]
    assert saved["when"]["kind"] == "cron" and saved["when"]["cron"] == "0 9 * * 1-5"
    assert page.errors == []


def test_an_input_read_with_a_connector(page, studio, monkeypatch):
    from agent_flow_studio.connections import actions
    calls = []

    async def fake_run(name, action, params=None, **kw):  # the site, as the server would see it
        calls.append((name, action, params))
        return {"status": 200, "body": {"item": {"price": "Now 19.90 EUR"}}}
    monkeypatch.setattr(actions, "run", fake_run)
    assert page.request.put(f"{studio}/api/connections/shop", headers=H, data=SHOP).ok
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Schedules…").click()
    win = page.get_by_role("dialog", name="Schedules")
    win.get_by_role("radiogroup", name="Where Topic comes from").get_by_role("radio", name="Read with a connector").click()
    expect(win.get_by_role("combobox", name="Connector")).to_have_value("shop")
    expect(win.get_by_role("combobox", name="Read action")).to_have_value("price")
    win.get_by_role("textbox", name="sku *").fill("K1")
    win.get_by_role("textbox", name="Field *").fill("item.price")
    win.get_by_text("Take only a part (regular expression)").click()
    win.get_by_role("textbox", name="Take only a part (regular expression)").fill("([0-9.]+)")
    win.get_by_role("button", name="Test the read").click()
    expect(win.get_by_role("status").filter(has_text="Value now")).to_have_text("Value now: 19.90 (text)")
    win.get_by_role("checkbox", name="Also as a Windows notification").check()
    win.get_by_role("button", name="Save schedule").click()
    expect(win.get_by_role("group", name="State of the schedule")).to_be_visible()
    s = page.request.get(f"{studio}/api/schedules").json()["schedules"][0]
    assert s["desktop"] is True
    assert s["inputs"]["topic"] == {"connector": "shop", "action": "price", "params": {"sku": "K1"},
                                    "field": "item.price", "match": "([0-9.]+)"}
    checked(s["id"])
    at(s["next"])  # the time comes: the studio reads the price, then starts the run
    deadline = time.time() + 10
    while time.time() < deadline and not page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"]:
        time.sleep(0.2)
    run = page.request.get(f"{studio}/api/flows/parallel/runs").json()["runs"][0]
    assert run["schedule"] == s["id"]
    io = page.request.get(f"{studio}/api/io/{run['input']}?flow=parallel")
    assert "19.90" in io.text(), io.text()[:300]
    assert len(calls) == 2  # Test now, then the scheduled read
    assert page.errors == []


# --- stage 3: with the studio closed, and the pre-approved message ------------------------------
CHAT = {"type": "http_api", "base_url": "https://chat.example.invalid", "auth": {"method": "none"},
        "access": "write", "actions": {"post": {"description": "Posts a message.", "access": "write",
                                                "method": "POST", "path": "/m", "body": {"text": "{text}"},
                                                "params": {"text": {"description": "The message."}}}}}


def test_a_schedule_that_runs_with_the_studio_closed(page, studio, monkeypatch):
    from pathlib import Path as P

    from agent_flow_studio import system_tasks as st
    monkeypatch.setenv("AFS_SYSTEM_TASKS_OFF", "0")
    monkeypatch.setattr(st, "_windows", lambda: True)
    tasks: dict = {}

    def fake(args):  # the Windows Task Scheduler, as the studio sees it
        if args[0] == "/Create":
            tasks[args[2]] = P(args[4]).read_text(encoding="utf-16")
            return 0, "SUCCESS"
        if args[0] == "/Query":
            return (0, tasks[args[2]]) if args[2] in tasks else (1, "ERROR")
        tasks.pop(args[2], None)
        return 0, "ok"
    monkeypatch.setattr(st, "_schtasks", fake)
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Schedules…").click()
    win = page.get_by_role("dialog", name="Schedules")
    win.get_by_role("textbox", name="Topic *").fill("agents")
    win.get_by_role("radio", name="Also with the studio closed (Windows Task Scheduler)").check()
    win.get_by_role("button", name="Save schedule").click()
    ask = page.get_by_role("dialog", name="Review before saving")
    expect(ask).to_contain_text("also with the studio closed")
    ask.get_by_role("button", name="Save and allow").click()
    status = win.get_by_role("group", name="State of the schedule")
    expect(status).to_contain_text("Windows task")
    expect(status).to_contain_text("Registered")
    assert len(tasks) == 1 and "agent_flow_studio.scheduled" in next(iter(tasks.values()))
    win.get_by_role("button", name="Pause").click()
    expect(status).to_contain_text("Removed while the schedule is paused")
    assert tasks == {}
    assert page.errors == []


def test_a_pre_approved_message(page, studio):
    assert page.request.put(f"{studio}/api/connections/chat", headers=H, data=CHAT).ok
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Schedules…").click()
    win = page.get_by_role("dialog", name="Schedules")
    win.get_by_role("textbox", name="Topic *").fill("agents")
    win.get_by_role("checkbox", name="Also send a message with a connector when a run ends").check()
    expect(win.get_by_role("combobox", name="Action")).to_have_value("post")
    text = win.get_by_role("textbox", name="text *")
    text.fill("Research: ")
    win.get_by_role("button", name="{status}").click()
    expect(text).to_have_value("Research: {status}")
    expect(win).to_contain_text("Not approved yet")
    win.get_by_role("button", name="Save schedule").click()
    ask = page.get_by_role("dialog", name="Review before saving")
    expect(ask).to_contain_text("chat · post")
    expect(ask).to_contain_text("Research: {status}")
    expect(ask).to_contain_text("Research: error")  # the example, as it would be sent
    ask.get_by_role("button", name="Save and allow").click()
    expect(win).to_contain_text("Approved: only this action with these texts is sent.")
    s = page.request.get(f"{studio}/api/schedules").json()["schedules"][0]
    assert s["notice_approved"] is True and "approval" not in s["notice_action"]
    text.fill("Research: {status} changed")
    expect(win).to_contain_text("Not approved yet")
    assert page.errors == []
