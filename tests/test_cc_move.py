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
    # extra.md is a free input: nothing in the flow writes it
    assert [(x["code"], x["nodes"]) for x in p.lost] == [("cc.move_model", ["b"]),
                                                         ("cc.move_reads", ["b"])]
    assert p.lost[1]["params"] == {"files": "b: extra.md"}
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
    done = move.plan(answer, {}, "app").info
    assert [(x["code"], x["nodes"], x["params"]) for x in done] == [
        ("cc.move_done", ["g"], {"step": "done"})]


def test_bridged_start_and_dead_ends(ws):
    action = {"connector": "crm", "name": "get", "outputs": {"val": {"from": "v"}}}
    # (a) a left-out start: its links and their `if` are listed, its first successor starts
    spec = _spec(start="f", agents={
        "f": {"description": "F", "action": action, "outputs": {"val": {"type": "text"}}},
        "a": {"description": "A", "prompt": "A", "inputs": {"v": {"from": "f.val"}}}},
        edges=[{"from": "f", "to": "a", "if": "f.val == 'ok'"}])
    p = move.plan(spec, {}, "app")
    assert list(p.flow.steps) == ["a"]
    lost = {x["code"]: x for x in p.lost}
    assert lost["cc.move_dropped"]["nodes"] == ["f"]
    assert lost["cc.move_dropped"]["params"] == {"links": "f→a (f.val == 'ok')"}
    # (c) the reader of a left-out node's output keeps the file, and the plan says nobody writes it
    assert p.flow.steps["a"].reads == ["val.md"]
    assert lost["cc.move_reads"]["nodes"] == ["a"]
    assert lost["cc.move_reads"]["params"] == {"files": "a: val.md"}
    # (b) a left-out node with no outgoing links: the links into it are listed
    spec = _spec(agents={
        "a": {"description": "A", "prompt": "A"},
        "f": {"description": "F", "action": action, "outputs": {"val": {"type": "text"}}}},
        edges=[{"from": "a", "to": "f", "if": "input.x == 1", "when": ""}], inputs={"x": {
            "type": "number"}}, task="Do it.")
    p = move.plan(spec, {}, "app")
    assert p.flow.edges == []
    got = next(x for x in p.lost if x["code"] == "cc.move_dropped")
    assert got["params"] == {"links": "a→f (input.x == 1)"} and got["nodes"] == ["f"]


def test_vars_are_filled_in(ws):
    _, w = ws
    ws_file = w.folder / "workspace.yaml"
    data = yaml.safe_load(ws_file.read_text(encoding="utf-8"))
    data["vars"] = {"team": "core"}
    data["environments"] = {"dev": {"kind": "dev", "vars": {"stage": "test"}},
                            "prod": {"kind": "prod", "vars": {"stage": "live"}}}
    ws_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    with workspaces.using(workspaces.get("w"), "prod"):
        spec = _spec(agents={
            "a": {"description": "For {vars.team}", "prompt_file": "prompts/a.md"},
            "b": {"description": "B", "prompt": "Team {vars.team}."}},
            gates={"s": {"kind": "stop", "label": "S", "message": "Done in {vars.stage}."}},
            edges=[{"from": "a", "to": "b", "if": "vars.stage == 'live'"},
                   {"from": "b", "to": "s"}])
        p = move.plan(spec, {"prompts/a.md": "Work on {vars.stage}."}, "app")
        bad = _spec(agents={"a": {"description": "A", "prompt": "{vars.nope}"}})
        with pytest.raises(ValueError):  # an unknown variable: as when the flow loads
            move.plan(bad, {}, "app")
    a, b = p.agents
    assert a.body == "Work on live." and a.description == "For core" and b.body == "Team core."
    assert p.flow.steps["s"].message == "Done in live."
    # the `if` keeps vars.stage as a name; its words give the value
    assert p.flow.edges[0].when == "\"live\" is 'live'"
    assert p.when_from_if[0]["if"] == "vars.stage == 'live'"
    # only text that depends on the environment is named (team is the same everywhere)
    assert [(x["code"], x["nodes"]) for x in p.info] == [("cc.move_vars", ["a", "s"])]


def test_roots_are_filled_in(ws, tmp_path):
    _, w = ws
    ws_file = w.folder / "workspace.yaml"
    data = yaml.safe_load(ws_file.read_text(encoding="utf-8"))
    (tmp_path / "docs").mkdir()
    data["roots"]["docs"] = {"path": str(tmp_path / "docs")}
    ws_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    with workspaces.using(workspaces.get("w")):
        spec = _spec(agents={
            "a": {"description": "A", "prompt_file": "prompts/a.md"},
            "b": {"description": "B", "prompt": "See {roots.docs}/guide.md."}},
            edges=[{"from": "a", "to": "b"}])
        # the target root is the folder Claude Code works in: "."
        p = move.plan(spec, {"prompts/a.md": "Look in {roots.app}/src."}, "app")
        only_own = move.plan(_spec(agents={"a": {"description": "A",
                                                 "prompt": "Look in {roots.app}"}}), {}, "app")
    a, b = p.agents
    assert a.body == "Look in ./src."
    assert only_own.agents[0].body == "Look in ." and only_own.info == []
    # another root stays a folder of this machine, and the plan says so
    assert b.body == f"See {(tmp_path / 'docs').resolve()}/guide.md."
    assert [(x["code"], x["nodes"], x["params"]) for x in p.info] == [
        ("cc.move_roots", ["b"], {"roots": "docs"})]


def test_existing_skill_folder_is_refused(ws):
    root, w = ws
    folder = root / ".claude" / "skills" / "pipeline"
    folder.mkdir(parents=True)
    (folder / "notes.md").write_text("mine", encoding="utf-8")
    spec, prompts = _pipeline(w)
    p = move.plan(spec, prompts, "app")
    assert {f["kind"]: f["exists"] for f in p.files if f["kind"] != "agent"} == {
        "skill": True, "studio": True}
    with pytest.raises(move.MoveRefused) as e:
        move.apply(p, w.flows_dir / "pipeline")
    assert e.value.item["code"] == "cc.move_exists" and e.value.paths == [str(folder)]
    assert [x.name for x in (root / ".claude").rglob("*") if x.is_file()] == ["notes.md"]
    assert b"moved_to" not in (w.flows_dir / "pipeline" / "flow.yaml").read_bytes()


def test_skill_name_uses_hyphens(ws):
    p = move.plan(_spec(name="my_flow"), {}, "app")
    assert p.name == "my-flow" and p.agents[0].name == "my-flow-a"
    assert {Path(f["path"]).parent.name for f in p.files if f["kind"] != "agent"} == {"my-flow"}
    assert move.moved_to(p) == "app/.claude/skills/my-flow"
    assert "name: my-flow\n" in move.skill_text(p)


def test_apply_removes_its_files_when_a_write_fails(ws, monkeypatch):
    root, w = ws
    spec, prompts = _pipeline(w)
    p = move.plan(spec, prompts, "app")
    flow_yaml = w.flows_dir / "pipeline" / "flow.yaml"
    old = flow_yaml.read_bytes()
    real = move._doc.atomic_write
    calls = []

    def flaky(path, text):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(move._doc, "atomic_write", flaky)
    with pytest.raises(OSError):
        move.apply(p, w.flows_dir / "pipeline")
    assert not [x for x in (root / ".claude").rglob("*") if x.is_file()]
    assert flow_yaml.read_bytes() == old


def test_a_failed_move_can_be_tried_again(ws, monkeypatch):
    root, w = ws
    agents_dir = root / ".claude" / "agents"
    agents_dir.mkdir(parents=True)  # existed before: it stays
    (agents_dir / "other.md").write_text("mine", encoding="utf-8")
    spec, prompts = _pipeline(w)
    flow_dir = w.flows_dir / "pipeline"
    real = move._doc.atomic_write

    def last_fails(path, text):
        if Path(path).name == "flow.yaml":
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(move._doc, "atomic_write", last_fails)
    with pytest.raises(OSError):
        move.apply(move.plan(spec, prompts, "app"), flow_dir)
    assert not (root / ".claude" / "skills").exists()  # made by the move: gone again
    assert agents_dir.is_dir() and [x.name for x in agents_dir.iterdir()] == ["other.md"]
    monkeypatch.setattr(move._doc, "atomic_write", real)
    p = move.plan(spec, prompts, "app")
    assert not any(f["exists"] for f in p.files)
    move.apply(p, flow_dir)
    assert (root / ".claude" / "skills" / "pipeline" / "SKILL.md").is_file()
    assert b"moved_to" in (flow_dir / "flow.yaml").read_bytes()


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
    # the skill "con" is a device name; its agent con-a is not
    got = move.plan(spec, {}, "app").lost
    assert [(x["code"], x["params"]) for x in got] == [("cc.move_name", {"names": "con"})]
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
    r = client.post(url, json={"root": "nope"})
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "cc.move_root",
                                  "msg": "nope is not a root of this workspace",
                                  "params": {"root": "nope"}}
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
    assert plan["skill_name"] == "pipeline" and plan["problems"] == []
    assert [x["code"] for x in plan["info"]] == ["cc.move_done"]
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


def test_underscore_flow_moves_under_its_skill_name(client, ws):
    root, w = ws
    d = w.flows_dir / "my_pipe"
    shutil.copytree(w.flows_dir / "pipeline", d)
    f = d / "flow.yaml"
    f.write_bytes(f.read_bytes().replace(b"name: pipeline\n", b"name: my_pipe\n"))
    plan = client.post("/api/flows/my_pipe/to-claude-code", json={"root": "app"}).json()
    assert plan["skill_name"] == "my-pipe" and plan["moved_to"] == "app/.claude/skills/my-pipe"
    r = client.post("/api/flows/my_pipe/to-claude-code/apply", headers=PERSON,
                    json={"root": "app"})
    assert r.status_code == 200, r.text
    assert r.json() == {"name": "my-pipe"}
    assert (root / ".claude" / "skills" / "my-pipe" / "SKILL.md").is_file()
    assert [x["name"] for x in client.get("/api/flows").json()] == ["pipeline"]
    assert [x["name"] for x in client.get("/api/cc-flows").json()] == ["my-pipe"]


def test_plan_shows_the_problems_of_the_result(client, ws):
    _, w = ws
    d = w.flows_dir / "split"
    d.mkdir()
    action = {"connector": "crm", "name": "get"}
    raw = {"name": "split", "title": "Split", "execution": "graph", "task": "Do {input}.",
           "start": "f", "agents": {"f": {"description": "F", "action": action},
                                    "a": {"description": "A", "prompt": "A"},
                                    "b": {"description": "B", "prompt": "B"}},
           "edges": [{"from": "f", "to": "a"}, {"from": "f", "to": "b"}]}
    (d / "flow.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    plan = client.post("/api/flows/split/to-claude-code", json={"root": "app"}).json()
    assert [p["code"] for p in plan["problems"]] == ["cc.unreachable"]
    assert plan["problems"][0]["nodes"] == ["b"]


def test_route_errors_have_codes(client, ws):
    _, w = ws
    f = w.flows_dir / "pipeline" / "flow.yaml"
    f.write_bytes(f.read_bytes() + b"moved_to: app/.claude/skills/pipeline\n")
    r = client.post("/api/flows/pipeline/to-claude-code", json={"root": "app"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "cc.move_moved"
    f.write_bytes(b"version: 1\nname: pipeline\n")
    r = client.post("/api/flows/pipeline/to-claude-code", json={"root": "app"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "cc.move_invalid"


def test_public_root_checks_private_terms(client, ws, tmp_path, monkeypatch):
    root, _ = ws
    monkeypatch.chdir(tmp_path)
    (tmp_path / "private_terms.txt").write_text("Triage\n", encoding="utf-8")
    monkeypatch.setattr(S, "_in_public_repo", lambda p: True)
    r = client.post("/api/flows/pipeline/to-claude-code/apply", headers=PERSON,
                    json={"root": "app"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "publish.private_terms"
    assert not (root / ".claude").exists()
