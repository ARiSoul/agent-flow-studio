from pathlib import Path

from agent_flow_studio.claude_code.agents import CCAgent, list_agents
from agent_flow_studio.claude_code.block import CCFlow, read_skill
from agent_flow_studio.claude_code.check import check

FIX = Path(__file__).parent / "fixtures/claude_code"


def _agent(name="a", tools=None, model=None) -> CCAgent:
    return CCAgent(name, "", ["Read"] if tools is None else tools, model, "", Path(f"{name}.md"), False)


def _flow(steps, edges=(), inputs=None) -> CCFlow:
    return CCFlow.model_validate({"title": "t", "inputs": inputs or {}, "steps": steps,
                                  "edges": list(edges)})


def _codes(flow, agents=None, **kw):
    agents = {"a": _agent()} if agents is None else agents
    return [p["code"] for p in check(flow, agents, **kw)]


def test_reference_flow_is_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("AFS_CLAUDE_HOME", str(tmp_path / "home"))
    sk = read_skill((FIX / "skills/review-loop/SKILL.md").read_text(encoding="utf-8"))
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    import shutil
    shutil.copytree(FIX / "agents", root / ".claude/agents")
    assert check(sk.flow, list_agents([root]), roots=[root]) == []


def test_agent_missing():
    f = _flow({"s": {"agent": "ghost"}})
    ps = check(f, {})
    assert [p["code"] for p in ps] == ["cc.agent_missing"] and ps[0]["nodes"] == ["s"]
    assert ps[0]["params"] == {"agent": "ghost"} and "ghost" in ps[0]["msg"]


def test_agent_unreadable(tmp_path):
    (tmp_path / ".claude/agents").mkdir(parents=True)
    (tmp_path / ".claude/agents/bad.md").write_bytes(b"\xff")
    f = _flow({"s": {"agent": "bad"}})
    assert _codes(f, {}, roots=[tmp_path]) == ["cc.agent_unreadable"]


def test_tool_unknown():
    f = _flow({"s": {"agent": "a"}})
    assert _codes(f, {"a": _agent(tools=["Read", "Teleport"])}) == ["cc.tool_unknown"]
    assert _codes(f, {"a": _agent(tools=["mcp__x__y"])}) == []
    assert _codes(f, {"a": _agent(tools=[])}) == []


def test_model_unknown():
    f = _flow({"s": {"agent": "a"}})
    assert _codes(f, {"a": _agent(model="gpt-9")}) == ["cc.model_unknown"]
    assert _codes(f, {"a": _agent(model="opus")}) == []
    assert _codes(f, {"a": _agent(model=None)}) == []
    # CLI unknown: any claude-* id is accepted; a provider prefix never is
    assert _codes(f, {"a": _agent(model="claude-opus-9-9")}, models=[]) == []
    assert _codes(f, {"a": _agent(model="aws/claude-opus-9-9")}, models=[]) == ["cc.model_unknown"]
    # CLI known: only its ids
    assert _codes(f, {"a": _agent(model="claude-x-1")}, models=["claude-y-1"]) == ["cc.model_unknown"]
    assert _codes(f, {"a": _agent(model="claude-y-1")}, models=["claude-y-1"]) == []


def test_edge_step():
    f = _flow({"s": {"agent": "a"}}, [{"from": "s", "to": "nowhere"}])
    ps = check(f, {"a": _agent()})
    assert [p["code"] for p in ps] == ["cc.edge_step"] and ps[0]["nodes"] == []


def test_on_needs_human():
    f = _flow({"s": {"agent": "a"}, "t": {"agent": "a"}}, [{"from": "s", "to": "t", "on": "reply"}])
    assert _codes(f) == ["cc.on_needs_human"]


def test_human_no_approve():
    f = _flow({"g": {"gate": "human"}, "t": {"agent": "a"}}, [{"from": "g", "to": "t", "on": "reply"}])
    ps = check(f, {"a": _agent()})
    assert [p["code"] for p in ps] == ["cc.human_no_approve"] and ps[0]["nodes"] == ["g"]


def test_unreachable_is_one_message():
    f = _flow({"s": {"agent": "a"}, "x": {"agent": "a"}, "y": {"agent": "a"}})
    ps = check(f, {"a": _agent()})
    assert [p["code"] for p in ps] == ["cc.unreachable"] and ps[0]["nodes"] == ["x", "y"]


def test_key_twice():
    f = _flow({"s": {"agent": "a"}}, inputs={"p": {"key": True}, "q": {"key": True}})
    assert _codes(f) == ["cc.key_twice"]


def test_stop_has_out():
    f = _flow({"s": {"agent": "a"}, "e": {"gate": "stop"}, "t": {"agent": "a"}},
              [{"from": "s", "to": "e"}, {"from": "e", "to": "t"}])
    ps = check(f, {"a": _agent()})
    assert [p["code"] for p in ps] == ["cc.stop_has_out"] and ps[0]["nodes"] == ["e"]
