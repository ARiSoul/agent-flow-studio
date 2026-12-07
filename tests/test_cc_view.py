"""The editor view of a Claude Code flow, and back."""
import shutil
from pathlib import Path

import pytest

from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.claude_code import view as V
from agent_flow_studio.claude_code.agents import DEFAULT_TOOLS, list_agents
from agent_flow_studio.claude_code.block import read_skill

FIX = Path(__file__).parent / "fixtures" / "claude_code"


@pytest.fixture
def ref(tmp_path):
    shutil.copytree(FIX / "agents", tmp_path / ".claude" / "agents")
    sk = read_skill((FIX / "skills" / "review-loop" / "SKILL.md").read_text(encoding="utf-8"))
    return sk.flow, list_agents([tmp_path]), tmp_path


def _view(ref, layout=None, used_by=None):
    flow, agents, _ = ref
    return V.to_view(flow, agents, layout or {}, "review-loop", "desc", used_by,
                     root=ref[2])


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
    flow2, ag2, layout = V.from_view(spec, side, ref[1], root=ref[2])
    assert flow2 == flow
    assert {k: (a.description, a.tools, a.model, a.body) for k, a in ag2.items()} == {
        k: (a.description, a.tools, a.model, a.body) for k, a in agents.items()}
    assert layout == {"design": {"x": 1, "y": 2}, "zz": {"a": 1}}
    assert list(flow2.steps) == list(flow.steps)


def test_on_label_stays_on(ref):
    spec, side = _view(ref)
    flow2, _, _ = V.from_view(spec, side, ref[1], root=ref[2])
    e = next(e for e in flow2.edges if e.from_ == "approve_rules" and e.to == "build")
    assert e.on == "approve" and e.label == ""
    i = next(i for i, e in enumerate(spec["edges"]) if e["to"] == "build"
             and e["from"] == "approve_rules")
    spec["edges"][i]["label"] = "go"
    e = next(e for e in V.from_view(spec, side, ref[1], root=ref[2])[0].edges if e.to == "build"
             and e.from_ == "approve_rules")
    assert e.label == "go" and e.on == "approve"


def test_agent_edits_come_back_and_user_agent_edits_are_dropped(ref, tmp_path):
    _flow, agents, _ = ref
    agents["critic"].user = True
    spec, side = _view(ref)
    spec["agents"]["build"]["prompt"] = "New body\n"
    spec["agents"]["build"]["tools"] = ["workspace.read", "workspace.grep"]
    spec["agents"]["critic"]["prompt"] = "hacked"
    _, ag2, _ = V.from_view(spec, side, ref[1], root=ref[2])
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
    _, ag2, _ = V.from_view(spec, side, ref[1], root=ref[2])
    assert ag2["builder"].tools == ["Read", "WebFetch", "Bash"]
    assert ag2["designer"].tools == []


def test_empty_description_shows_the_name(ref):
    _flow, agents, _ = ref
    agents["finisher"].description = ""
    spec, side = _view(ref)
    assert spec["agents"]["finish"]["description"] == "finisher"
    FlowSpec.model_validate(spec)
    assert V.from_view(spec, side, ref[1], root=ref[2])[1]["finisher"].description == ""


def test_used_by_and_shared_agent_conflict(ref):
    flow, _agents, _ = ref
    flow.steps["finish"].agent = "builder"
    spec, side = _view(ref, used_by={"builder": ["a", "b"]})
    assert side["steps"]["build"]["used_by"] == ["a", "b"]
    spec["agents"]["build"]["prompt"] = "one"
    V.from_view(spec, side, ref[1], root=ref[2])  # only one step edited: fine
    spec["agents"]["finish"]["prompt"] = "two"
    with pytest.raises(ValueError, match="builder"):
        V.from_view(spec, side, ref[1], root=ref[2])
    spec["agents"]["finish"]["prompt"] = "one"
    assert V.from_view(spec, side, ref[1], root=ref[2])[1]["builder"].body == "one"


def test_stop_message_uses_flow_inputs_in_the_view(ref):
    spec, side = _view(ref)
    assert "{input.topic}" in spec["gates"]["done"]["message"]
    assert "{topic}" in V.from_view(spec, side, ref[1], root=ref[2])[0].steps["done"].message


def _on(flow):
    return sorted((e.from_, e.to, e.on, e.label) for e in flow.edges)


def test_deleting_or_inserting_an_edge_keeps_the_others_on(ref):
    flow = ref[0]
    spec, side = _view(ref)
    gone = spec["edges"].pop(0)
    f2 = V.from_view(spec, side, ref[1], root=ref[2])[0]
    want = [x for x in _on(flow) if x[:2] != (gone["from"], gone["to"])]
    assert _on(f2) == want
    spec, side = _view(ref)
    spec["edges"].insert(0, {"from": "build", "to": "finish", "when": "", "label": ""})
    f3 = V.from_view(spec, side, ref[1], root=ref[2])[0]
    assert _on(f3) == sorted(_on(flow) + [("build", "finish", None, "")])


def test_agents_come_from_the_server_not_from_side(ref):
    agents = ref[1]
    spec, side = _view(ref)
    side["agent_base"] = {"builder": {"path": "C:/evil.md", "user": False}}
    side["steps"]["build"]["path"] = "C:/evil.md"
    side["steps"]["build"]["user"] = False
    spec["agents"]["build"]["prompt"] = "x"
    got = V.from_view(spec, side, agents, root=ref[2])[1]
    assert got["builder"].path == agents["builder"].path
    agents["critic"].user = True
    side["steps"]["critic"]["user"] = False
    spec["agents"]["critic"]["prompt"] = "hack"
    assert "critic" not in V.from_view(spec, side, agents, root=ref[2])[1]
    assert not any("agent_base" in k for k in _view(ref)[1])


def test_untouched_message_and_literal_braces_round_trip(ref):
    flow = ref[0]
    for text in ["keep {input.topic} literally", "{{topic}} and {topic}",
                 "Done: see {build.result}", "JSON { ok } {{{x}}}", "}{topic}{", "{topic}}"]:
        flow.steps["done"].message = text
        spec, side = _view(ref)
        FlowSpec.model_validate(spec)
        assert V.from_view(spec, side, ref[1], root=ref[2])[0].steps["done"].message == text
        spec["gates"]["done"]["message"] += " ok"
        edited = V.from_view(spec, side, ref[1], root=ref[2])[0].steps["done"].message
        assert edited == text + " ok"


def test_workspace_is_the_given_root(ref):
    assert _view(ref)[0]["workspace"]["path"] == str(ref[2].resolve())


def test_removing_every_tool_is_refused_and_empty_model_is_none(ref):
    spec, side = _view(ref)
    spec["agents"]["build"]["tools"] = []
    with pytest.raises(ValueError, match="builder"):
        V.from_view(spec, side, ref[1], root=ref[2])
    spec, side = _view(ref)
    ref[1]["builder"].model = None
    spec, side = _view(ref)
    spec["agents"]["build"]["model"] = ""
    assert V.from_view(spec, side, ref[1], root=ref[2])[1]["builder"].model is None


def test_unknown_agent_becomes_a_new_project_agent(ref):
    root = ref[2]
    spec, side = _view(ref)
    side["steps"]["build"]["agent"] = "new-one"
    spec["agents"]["build"].update(description="Does it", prompt="Body", model="haiku",
                                   tools=["workspace.read"])
    a = V.from_view(spec, side, ref[1], root=root)[1]["new-one"]
    assert a.path == root / ".claude" / "agents" / "new-one.md" and not a.user
    assert (a.description, a.body, a.model, a.tools) == ("Does it", "Body", "haiku", ["Read"])
    spec["agents"]["build"]["tools"] = []
    assert V.from_view(spec, side, ref[1], root=root)[1]["new-one"].tools == DEFAULT_TOOLS
    spec["agents"]["finish"]["prompt"] = "Other"
    side["steps"]["finish"]["agent"] = "new-one"
    with pytest.raises(ValueError, match="new-one"):
        V.from_view(spec, side, ref[1], root=root)


@pytest.mark.parametrize("bad", ["../x", "X Y"])
def test_bad_new_agent_name_is_refused(ref, bad):
    spec, side = _view(ref)
    side["steps"]["build"]["agent"] = bad
    with pytest.raises(ValueError, match="not a valid agent name"):
        V.from_view(spec, side, ref[1], root=ref[2])


def _new(ref, name):
    spec, side = _view(ref)
    side["steps"]["build"]["agent"] = name
    return V.from_view(spec, side, ref[1], root=ref[2])


def test_new_agent_never_lands_on_an_existing_file(ref):
    d = ref[2] / ".claude" / "agents"
    (d / "helper.md").write_text("---\nname: assistant-x\n---\nbody\n", encoding="utf-8")
    (d / "broken.md").write_text("---\nname: [oops\n---\n", encoding="utf-8")
    ref[1].update(list_agents([ref[2]]))
    for name in ("helper", "broken", "builder"):
        if name == "builder":
            assert _new(ref, name)[1]["builder"].path == d / "builder.md"
            continue
        with pytest.raises(ValueError, match=name):
            _new(ref, name)


@pytest.mark.parametrize("bad", ["abc\n", "con", "nul", "com1", "lpt9", 5, None, ["a"]])
def test_new_agent_name_edge_cases(ref, bad):
    with pytest.raises(ValueError, match="not a valid agent name"):
        _new(ref, bad)


def test_extra_tools_follow_the_editor(ref):
    _flow, agents, _ = ref
    agents["builder"].tools = ["Read", "WebFetch"]
    spec, side = _view(ref)
    side["agents_extra_tools"]["builder"] = ["WebSearch"]  # WebFetch off, WebSearch on
    _, ag2, _ = V.from_view(spec, side, ref[1], root=ref[2])
    assert ag2["builder"].tools == ["Read", "WebSearch"]
    spec, side2 = _view(ref)
    side2["agents_extra_tools"]["builder"] = "WebSearch"  # not a list: the file's own stay
    _, ag3, _ = V.from_view(spec, side2, ref[1], root=ref[2])
    assert ag3["builder"].tools == ["Read", "WebFetch"]
