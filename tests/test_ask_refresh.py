"""Asking an agent for more after a run uses the step as the flow is saved now (tools, prompt),
not as it was when the run started, and tells the agent when the step changed. Fake SDK."""
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from agent_flow_studio.editor.runner import Runner

sys.path.insert(0, str(Path(__file__).parent))
from test_engine import FIX, agent_query, run, wait


@pytest.fixture
def flows(tmp_path: Path) -> Path:
    shutil.copytree(FIX / "parallel", tmp_path / "flows/parallel")
    return tmp_path / "flows"


def _ask(rn, r, text="Add a summary."):
    async def go():
        rn.ask(r.id, text, "writer")
        await wait(r)
    run(go())


def _first_run(flows, q):
    rn = Runner(flows, q)

    async def go():
        r = rn.start("parallel", inputs={"topic": "agents"}, run_id="a1")
        await wait(r)
        return r
    return rn, run(go())


def test_ask_uses_the_step_as_saved_now(flows):
    q = agent_query()
    rn, r = _first_run(flows, q)
    assert r.status == "gate"
    path = flows / "parallel" / "flow.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["agents"]["writer"]["prompt"] = "Write the report. NEW RULE: cite every source."
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    _ask(rn, r)
    last = q.log[-1]
    assert last["agent"] == "writer" and last["resume"] == "s-writer-1"  # the same session
    assert "NEW RULE" in str(last["options"].system_prompt)  # the prompt saved now
    assert "changed since you last worked on it" in last["prompt"]
    ask = next(e for e in r.events if e["type"] == "ask")
    assert ask["refreshed"] is True
    assert r.status == "gate"  # back where it was


def test_ask_without_changes_has_no_note(flows):
    q = agent_query()
    rn, r = _first_run(flows, q)
    _ask(rn, r)
    assert "changed since" not in q.log[-1]["prompt"]
    assert "refreshed" not in next(e for e in r.events if e["type"] == "ask")


def test_ask_refuses_a_flow_that_no_longer_loads(flows):
    from agent_flow_studio.editor.runner import RunError
    q = agent_query()
    rn, r = _first_run(flows, q)
    path = flows / "parallel" / "flow.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["start"] = "nobody"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(RunError) as e:
        rn.ask(r.id, "x", "writer")
    assert e.value.status == 400 and r.status == "gate"
