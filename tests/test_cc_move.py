"""Move to Claude Code: a studio flow becomes agent files and a SKILL.md (a plan first, nothing
written; then apply), and the old flow.yaml is marked `moved_to`."""
import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from agent_flow_studio import workspaces
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.claude_code import move
from agent_flow_studio.claude_code import scan as S
from agent_flow_studio.claude_code.agents import read_agent
from agent_flow_studio.claude_code.block import read_skill
from agent_flow_studio.claude_code.rules import rules_state
from agent_flow_studio.editor.server import create_app

PIPELINE = Path(__file__).parent / "fixtures" / "flows" / "pipeline"
H = {"X-Flow-Editor": "1"}
PERSON = {**H, "Sec-Fetch-Site": "same-origin"}


@pytest.fixture
def ws(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    monkeypatch.setattr(S, "_in_public_repo", lambda p: False)
    w = workspaces.create("w", "repo", r)
    shutil.copytree(PIPELINE, w.flows_dir / "pipeline")
    with workspaces.using(w):
        yield r, w


def _pipeline(w) -> tuple[FlowSpec, dict[str, str]]:
    d = w.flows_dir / "pipeline"
    spec = FlowSpec.model_validate(yaml.safe_load((d / "flow.yaml").read_text(encoding="utf-8")))
    prompts = {f"prompts/{p.name}": p.read_text(encoding="utf-8")
               for p in (d / "prompts").glob("*.md")}
    return spec, prompts


def _all(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if ".agent-flow" not in p.parts)


def _spec(**kw) -> FlowSpec:
    base = {"name": "demo", "title": "Demo", "execution": "graph", "task": "Do {input}.",
            "start": "a", "agents": {"a": {"description": "A", "prompt": "Do A."}}}
    return FlowSpec.model_validate({**base, **kw})


def test_move_plan_of_the_pipeline_fixture(ws):
    root, w = ws
    spec, prompts = _pipeline(w)
    before = _all(root)
    p = move.plan(spec, prompts, "app")
    assert _all(root) == before  # nothing written
    names = [a.name for a in p.agents]
    # in the order the links reach them from the start
    assert names == ["pipeline-triage", "pipeline-identity", "pipeline-current-state",
                     "pipeline-log-investigator", "pipeline-responder", "pipeline-cross-checker",
                     "pipeline-diagnostician"]
    agents = {a.name: a for a in p.agents}
    tri = agents["pipeline-triage"]
    assert tri.path == root / ".claude" / "agents" / "pipeline-triage.md"
    assert tri.body == prompts["prompts/triage.md"]
    assert tri.description.startswith("Reads the request")
    # artifacts.* tools become work-folder files: Read for what it reads, Write for what it writes
    assert tri.tools == ["Write"]
    assert agents["pipeline-identity"].tools == ["Read", "Write"]
    kinds = {(f["kind"], Path(f["path"]).name) for f in p.files}
    assert ("skill", "SKILL.md") in kinds and ("studio", "studio.json") in kinds
    assert ("agent", "pipeline-responder.md") in kinds
    assert all(f["exists"] is False for f in p.files)
    # steps keep the ids, the start first; gates stay gates; legacy reads/writes stay files
    assert next(iter(p.flow.steps)) == "triage"
    assert p.flow.steps["triage"].agent == "pipeline-triage"
    assert p.flow.steps["triage"].writes == ["01_triage.json"]
    assert p.flow.steps["identity"].reads == ["01_triage.json"]
    assert p.flow.steps["user_not_found"].gate == "stop"
    assert p.flow.steps["approve_reply"].gate == "human"
    assert p.flow.steps["approve_reply"].shows == ["07_reply.md", "07_note.md"]
    assert p.flow.inputs["input"].key is True
    assert any(e.from_ == "triage" and e.to == "identity" and e.when == "the triage is complete"
               for e in p.flow.edges)
    # an orchestrator flow moves by its edges
    assert [x["code"] for x in p.lost] == ["cc.move_orchestrator"]


def test_tools_and_model_map(ws):
    spec = _spec(model="sonnet", agents={
        "a": {"description": "A", "prompt": "Do A.",
              "tools": ["workspace.read", "workspace.grep", "workspace.git", "workspace.edit",
                        "io.get_inputs"],
              "inputs": {"topic": {"from": "input.topic"}},
              "outputs": {"plan": {"type": "markdown"}, "items": {"type": "json"}}},
        "b": {"description": "B", "prompt": "Do B.", "model": "gw/some-model",
              "inputs": {"plan": {"from": "a.plan"}, "extra": {}}}},
        inputs={"topic": {"type": "text"}}, task="Do it.", workspace={"path": "."},
        edges=[{"from": "a", "to": "b"}])
    p = move.plan(spec, {}, "app")
    a, b = p.agents
    assert a.tools == ["Read", "Grep", "Bash", "Edit", "Write"] and a.model == "sonnet"
    assert b.model is None
    assert [(x["code"], x["nodes"]) for x in p.lost] == [("cc.move_model", ["b"])]
    st = p.flow.steps
    assert st["a"].reads == ["inputs.md"] and st["a"].writes == ["plan.md", "items.json"]
    assert "plan.md (markdown)" in st["a"].note and "items.json (json)" in st["a"].note
    assert st["b"].reads == ["plan.md", "extra.md"]


def test_gate_decision_ifs_become_on(ws):
    spec = _spec(
        inputs={"mode": {"type": "text"}}, task="Do it.",
        agents={"a": {"description": "A", "prompt": "A", "outputs": {"size": {"type": "number"}}},
                "b": {"description": "B", "prompt": "B"},
                "c": {"description": "C", "prompt": "C"}, "d": {"description": "D", "prompt": "D"}},
        gates={"ok": {"kind": "human", "label": "Check the plan"},
               "pick": {"kind": "decision", "label": "Pick"}},
        edges=[{"from": "a", "to": "ok"},
               {"from": "ok", "to": "pick", "if": 'ok.decision == "approve"'},
               {"from": "ok", "to": "a", "if": "ok.decision != 'approve'"},
               {"from": "pick", "to": "b", "if": "a.size > 3"},
               {"from": "pick", "to": "c"},
               {"from": "b", "to": "d", "if": 'input.mode == "x"'}])
    p = move.plan(spec, {}, "app")
    assert "pick" not in p.flow.steps
    es = {(e.from_, e.to): e for e in p.flow.edges}
    assert es[("ok", "b")].on == "approve" and es[("ok", "b")].when == "a.size is more than 3"
    assert es[("ok", "c")].on == "approve" and es[("ok", "c")].when == "otherwise"
    assert es[("ok", "a")].on == "reply" and es[("ok", "a")].when == ""
    assert es[("b", "d")].on is None and es[("b", "d")].when == 'input.mode is "x"'
    assert p.flow.steps["ok"].note == "Check the plan"
    assert p.when_from_if == [
        {"edge": "ok→b", "if": "a.size > 3", "when": "a.size is more than 3"},
        {"edge": "b→d", "if": 'input.mode == "x"', "when": 'input.mode is "x"'}]
    assert p.lost == []
    answer = _spec(agents={"a": {"description": "A", "prompt": "A"}},
                   gates={"g": {"kind": "human", "label": "G"}},
                   edges=[{"from": "a", "to": "g"},
                          {"from": "g", "to": "a", "if": 'g.decision == "answer"'},
                          {"from": "g", "to": "a", "if": 'g.decision == "reject"'}])
    got = move.plan(answer, {}, "app").flow
    # a human gate with no link on approve ends the flow there, as in the studio
    assert [(e.to, e.on) for e in got.edges] == [("g", None), ("a", "reply"), ("a", "reply"),
                                                 ("done", "approve")]
    assert got.steps["done"].gate == "stop"


def test_lost_parts_are_listed(ws):
    spec = _spec(
        autonomy="auto",
        agents={"a": {"description": "A", "prompt": "A", "connections": ["crm"]},
                "fetch": {"description": "Fetch", "action": {"connector": "crm", "name": "get"}},
                "b": {"description": "B", "prompt": "B"}},
        edges=[{"from": "a", "to": "fetch"}, {"from": "fetch", "to": "b"}])
    p = move.plan(spec, {}, "app")
    codes = {x["code"]: x["nodes"] for x in p.lost}
    assert set(codes) == {"cc.move_connector", "cc.move_action", "cc.move_auto"}
    assert codes["cc.move_connector"] == ["a"] and codes["cc.move_action"] == ["fetch"]
    assert all(x["msg"] for x in p.lost)
    # the action node is left out and its edges join around it
    assert "fetch" not in p.flow.steps
    assert [(e.from_, e.to) for e in p.flow.edges] == [("a", "b")]


def test_bad_agent_name_is_refused_in_the_plan(ws):
    spec = _spec(name="con", agents={"a": {"description": "A", "prompt": "A"}})
    p = move.plan(_spec(agents={"x" * 40: {"description": "A", "prompt": "A"}}, start="x" * 40,
                        name="y" * 30), {}, "app")
    assert [x["code"] for x in p.lost] == ["cc.move_name"]
    assert move.plan(spec, {}, "app").lost == []  # con-a is a name, not a device
    with pytest.raises(ValueError):
        move.apply(p, Path("unused"))


@pytest.fixture
def client(ws, tmp_path) -> TestClient:
    (tmp_path / "flows").mkdir()
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    c.cookies.set("afs_ws", "w")
    return c


def test_apply_refuses_existing_files(client, ws):
    root, w = ws
    url = "/api/flows/pipeline/to-claude-code"
    assert client.post(url, json={"root": "nope"}).status_code == 422
    taken = root / ".claude" / "agents" / "Pipeline-Triage.md"
    taken.parent.mkdir(parents=True)
    taken.write_text("mine", encoding="utf-8")
    got = client.post(url, json={"root": "app"}).json()
    hit = [f for f in got["files"] if Path(f["path"]).name == "pipeline-triage.md"]
    assert hit and hit[0]["exists"] is True
    before = _all(root)
    flow_yaml = (w.flows_dir / "pipeline" / "flow.yaml").read_bytes()
    assert client.post(f"{url}/apply", headers=H, json={"root": "app"}).status_code == 403
    r = client.post(f"{url}/apply", headers=PERSON, json={"root": "app"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "cc.move_exists"
    assert _all(root) == before and taken.read_text(encoding="utf-8") == "mine"
    assert (w.flows_dir / "pipeline" / "flow.yaml").read_bytes() == flow_yaml


def test_apply_marks_moved_to(client, ws):
    root, w = ws
    flow_yaml = w.flows_dir / "pipeline" / "flow.yaml"
    old = flow_yaml.read_bytes()
    assert [f["name"] for f in client.get("/api/flows").json()] == ["pipeline"]
    plan = client.post("/api/flows/pipeline/to-claude-code", json={"root": "app"}).json()
    assert plan["lost"][0]["code"] == "cc.move_orchestrator"
    assert plan["flow"]["steps"]["triage"]["agent"] == "pipeline-triage"
    assert not (root / ".claude").exists()
    r = client.post("/api/flows/pipeline/to-claude-code/apply", headers=PERSON,
                    json={"root": "app"})
    assert r.status_code == 200, r.text
    assert r.json() == {"name": "pipeline"}
    new = flow_yaml.read_bytes()
    assert new == old + b"moved_to: app/.claude/skills/pipeline\n"
    md = root / ".claude" / "skills" / "pipeline" / "SKILL.md"
    sk = read_skill(md.read_text(encoding="utf-8"))
    assert sk.error is None and sk.flow.title == "Example pipeline (tests)"
    assert rules_state(sk.doc.body) == "ok"
    text = (root / ".claude" / "agents" / "pipeline-identity.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: pipeline-identity\ndescription: Confirms")
    a = read_agent(root / ".claude" / "agents" / "pipeline-identity.md")
    assert a.name == "pipeline-identity" and a.tools == ["Read", "Write"]
    assert client.get("/api/flows").json() == []
    cc = client.get("/api/cc-flows").json()
    assert [(x["name"], x["valid"]) for x in cc] == [("pipeline", True)]
    assert client.get("/api/cc-flows/pipeline").json()["problems"] == []
    # once moved, it is gone from the studio
    assert client.post("/api/flows/pipeline/to-claude-code/apply", headers=PERSON,
                       json={"root": "app"}).status_code in (404, 409)


def test_public_root_checks_private_terms(client, ws, tmp_path, monkeypatch):
    root, _ = ws
    monkeypatch.chdir(tmp_path)
    (tmp_path / "private_terms.txt").write_text("Triage\n", encoding="utf-8")
    monkeypatch.setattr(S, "_in_public_repo", lambda p: True)
    r = client.post("/api/flows/pipeline/to-claude-code/apply", headers=PERSON,
                    json={"root": "app"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "publish.private_terms"
    assert not (root / ".claude").exists()
