"""The editor view of a Claude Code flow, and back."""
import shutil
from pathlib import Path

import pytest

from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.claude_code import view as V
from agent_flow_studio.claude_code.agents import list_agents
from agent_flow_studio.claude_code.block import read_skill

FIX = Path(__file__).parent / "fixtures" / "claude_code"


@pytest.fixture
def ref(tmp_path):
    shutil.copytree(FIX / "agents", tmp_path / ".claude" / "agents")
    sk = read_skill((FIX / "skills" / "review-loop" / "SKILL.md").read_text(encoding="utf-8"))
    return sk.flow, list_agents([tmp_path]), tmp_path


def _view(ref, layout=None, used_by=None):
    flow, agents, _ = ref
    return V.to_view(flow, agents, layout or {}, "review-loop", "desc", used_by)


def test_view_is_a_valid_flowspec(ref):
    spec, side = _view(ref, {"design": {"x": 1, "y": 2}})
    fs = FlowSpec.model_validate(spec)
    assert fs.execution == "graph" and fs.start == "design"
    assert fs.agents["build"].max_runs == 12
    assert fs.agents["build"].tools[0] == "workspace.read"
    assert fs.gates["approve_rules"].label == "approve_rules"
    assert fs.gates["done"].kind == "stop"
    assert [e.label for e in fs.edges if e.from_ == "review_round"] == [
        "another round", "reply", "approve"]
    assert side["steps"]["build"]["agent"] == "builder"


def test_view_round_trip(ref):
    flow, agents, _ = ref
    spec, side = _view(ref, {"design": {"x": 1, "y": 2}, "zz": {"a": 1}})
    flow2, ag2, layout = V.from_view(spec, side)
    assert flow2 == flow
    assert {k: (a.description, a.tools, a.model, a.body) for k, a in ag2.items()} == {
        k: (a.description, a.tools, a.model, a.body) for k, a in agents.items()}
    assert layout == {"design": {"x": 1, "y": 2}, "zz": {"a": 1}}
    assert list(flow2.steps) == list(flow.steps)


def test_on_label_stays_on(ref):
    spec, side = _view(ref)
    flow2, _, _ = V.from_view(spec, side)
    e = next(e for e in flow2.edges if e.from_ == "approve_rules" and e.to == "build")
    assert e.on == "approve" and e.label == ""
    i = next(i for i, e in enumerate(spec["edges"]) if e["to"] == "build"
             and e["from"] == "approve_rules")
    spec["edges"][i]["label"] = "go"
    e = next(e for e in V.from_view(spec, side)[0].edges if e.to == "build"
             and e.from_ == "approve_rules")
    assert e.label == "go" and e.on == "approve"


def test_agent_edits_come_back_and_user_agent_edits_are_dropped(ref, tmp_path):
    _flow, agents, _ = ref
    agents["critic"].user = True
    spec, side = _view(ref)
    spec["agents"]["build"]["prompt"] = "New body\n"
    spec["agents"]["build"]["tools"] = ["workspace.read", "workspace.grep"]
    spec["agents"]["critic"]["prompt"] = "hacked"
    _, ag2, _ = V.from_view(spec, side)
    assert "critic" not in ag2
    assert ag2["builder"].body == "New body\n"
    assert ag2["builder"].tools == ["Read", "Grep"]
    assert side["steps"]["critic"]["user"] is True


def test_extra_tools_and_all_tools(ref):
    _flow, agents, _ = ref
    agents["builder"].tools = ["Read", "WebFetch", "Bash"]
    agents["designer"].tools = []
    spec, side = _view(ref)
    assert spec["agents"]["build"]["tools"] == ["workspace.read", "workspace.bash"]
    assert side["agents_extra_tools"]["builder"] == ["WebFetch"]
    assert spec["agents"]["design"]["tools"] == [] and side["agents_extra_tools"]["designer"] == []
    _, ag2, _ = V.from_view(spec, side)
    assert ag2["builder"].tools == ["Read", "WebFetch", "Bash"]
    assert ag2["designer"].tools == []


def test_empty_description_shows_the_name(ref):
    _flow, agents, _ = ref
    agents["finisher"].description = ""
    spec, side = _view(ref)
    assert spec["agents"]["finish"]["description"] == "finisher"
    FlowSpec.model_validate(spec)
    assert V.from_view(spec, side)[1]["finisher"].description == ""


def test_used_by_and_shared_agent_conflict(ref):
    flow, _agents, _ = ref
    flow.steps["finish"].agent = "builder"
    spec, side = _view(ref, used_by={"builder": ["a", "b"]})
    assert side["steps"]["build"]["used_by"] == ["a", "b"]
    spec["agents"]["build"]["prompt"] = "one"
    V.from_view(spec, side)  # only one step edited: fine
    spec["agents"]["finish"]["prompt"] = "two"
    with pytest.raises(ValueError, match="builder"):
        V.from_view(spec, side)
    spec["agents"]["finish"]["prompt"] = "one"
    assert V.from_view(spec, side)[1]["builder"].body == "one"


def test_stop_message_uses_flow_inputs_in_the_view(ref):
    spec, side = _view(ref)
    assert "{input.topic}" in spec["gates"]["done"]["message"]
    assert "{topic}" in V.from_view(spec, side)[0].steps["done"].message
