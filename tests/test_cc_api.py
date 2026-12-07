"""The editor API of Claude Code flows: list, open, validate, save (with the disk check), the
conducting rules, the run command and the terminal (never opened in tests)."""
import base64
import json
import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from agent_flow_studio import claude_sessions, workspaces
from agent_flow_studio.claude_code import scan as S
from agent_flow_studio.editor.server import create_app

FIX = Path(__file__).parent / "fixtures" / "claude_code"
PIPELINE = Path(__file__).parent / "fixtures" / "flows" / "pipeline"
H = {"X-Flow-Editor": "1"}
PERSON = {**H, "Sec-Fetch-Site": "same-origin"}


def _skill(root: Path, name: str = "review-loop", edit=None) -> Path:
    d = root / ".claude" / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    text = (FIX / "skills" / "review-loop" / "SKILL.md").read_bytes().decode("utf-8")
    text = text.replace("name: review-loop", f"name: {name}")
    (d / "SKILL.md").write_bytes((edit(text) if edit else text).encode("utf-8"))
    return d / "SKILL.md"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    shutil.copytree(FIX / "agents", r / ".claude" / "agents")
    _skill(r)
    monkeypatch.setattr(S, "_in_public_repo", lambda p: False)
    workspaces.create("w", "repo", r)
    return r


@pytest.fixture
def client(repo, tmp_path) -> TestClient:
    (tmp_path / "flows").mkdir()
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    c.cookies.set("afs_ws", "w")
    return c


def _files(repo: Path) -> dict[str, bytes]:
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in sorted(repo.rglob("*"))
            if p.is_file() and ".agent-flow" not in p.parts}


def test_list_get_save_round_trip(client, repo):
    got = client.get("/api/cc-flows").json()
    assert got == [{"name": "review-loop", "title": "Review loop", "root": "app", "valid": True,
                    "public": False, "kind": "claude-code"}]
    body = client.get("/api/cc-flows/review-loop").json()
    assert body["read_only"] is False and body["root"] == "app" and body["problems"] == []
    assert Path(body["skill_path"]) == repo / ".claude" / "skills" / "review-loop" / "SKILL.md"
    assert body["side"]["steps"]["build"]["used_by"] == ["review-loop"]
    assert body["side"]["rules"] == "ok"
    names = {a["name"]: a for a in body["agents"]}
    assert {"designer", "builder", "critic", "finisher"} <= set(names)
    assert names["builder"]["used_by"] == ["review-loop"] and names["builder"]["user"] is False
    assert set(names["builder"]) == {"name", "description", "model", "tools", "body", "user",
                                     "shadows_user", "used_by", "hash"}
    before = _files(repo)
    # nothing changed: nothing is written, the stamp stays
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": body["spec"], "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 200, r.text
    assert r.json()["stamp"] == body["stamp"] and _files(repo) == before
    # a prompt, a position and an edge label change
    spec = body["spec"]
    spec["agents"]["design"]["prompt"] = "Goal: design it well.\n"
    spec["layout"]["design"] = {"x": 10, "y": 20}
    spec["edges"][0]["label"] = "ready"
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": spec, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 200, r.text
    # the agents it wrote, with their fields as written (a switch back takes these)
    (wrote,) = r.json()["agents"]
    assert wrote["name"] == "designer" and wrote["body"] == "Goal: design it well.\n"
    assert wrote["hash"] == r.json()["agent_base"]["designer"]
    after = _files(repo)
    agent = ".claude/agents/designer.md"
    assert after[agent].endswith(b"---\nGoal: design it well.\n")
    assert after[agent].startswith(before[agent].split(b"---\nGoal")[0])
    assert [k for k in after if after[k] != before.get(k)] == [
        k for k in after if k.endswith(("designer.md", "SKILL.md", "studio.json"))]
    again = client.get("/api/cc-flows/review-loop").json()
    assert again["stamp"] == r.json()["stamp"] != body["stamp"]
    assert again["spec"]["layout"]["design"] == {"x": 10, "y": 20}
    assert again["spec"]["edges"][0]["label"] == "ready"
    assert again["spec"]["agents"]["design"]["prompt"] == "Goal: design it well.\n"
    assert client.get("/api/cc-flows/review-loop/stamp").json() == {"stamp": again["stamp"]}
    # free text of SKILL.md outside the block stays
    md = (repo / ".claude/skills/review-loop/SKILL.md").read_text(encoding="utf-8")
    assert "owner: team-a" in md and "Notes for the conductor" in md


def test_save_refused_when_disk_changed(client, repo):
    body = client.get("/api/cc-flows/review-loop").json()
    md = repo / ".claude/skills/review-loop/SKILL.md"
    changed = md.read_bytes() + b"\nEdited in Claude Code.\n"
    md.write_bytes(changed)
    spec = body["spec"]
    spec["agents"]["design"]["prompt"] = "Mine."
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": spec, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 409
    got = r.json()
    assert got["detail"] == "changed"
    assert got["disk"]["stamp"] != body["stamp"]
    assert got["disk"]["stamp"] == client.get("/api/cc-flows/review-loop/stamp").json()["stamp"]
    assert md.read_bytes() == changed
    assert b"Mine." not in (repo / ".claude/agents/designer.md").read_bytes()


def test_force_needs_person(client, repo):
    body = client.get("/api/cc-flows/review-loop").json()
    md = repo / ".claude/skills/review-loop/SKILL.md"
    md.write_bytes(md.read_bytes() + b"\nOther.\n")
    spec = body["spec"]
    spec["agents"]["design"]["prompt"] = "Mine."
    req = {"spec": spec, "side": body["side"], "base": body["stamp"], "force": True}
    assert client.put("/api/cc-flows/review-loop", json=req).status_code == 403  # no csrf
    r = client.put("/api/cc-flows/review-loop", headers=H, json=req)
    assert r.status_code == 403 and b"Mine." not in (repo / ".claude/agents/designer.md").read_bytes()
    r = client.put("/api/cc-flows/review-loop", headers=PERSON, json=req)
    assert r.status_code == 200, r.text
    assert (repo / ".claude/agents/designer.md").read_bytes().endswith(b"Mine.")


def test_public_root_checks_private_terms(client, repo, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "private_terms.txt").write_text("AcmeCorp\n", encoding="utf-8")
    monkeypatch.setattr(S, "_in_public_repo", lambda p: True)
    S._public.clear()
    body = client.get("/api/cc-flows/review-loop").json()
    spec = body["spec"]
    spec["agents"]["design"]["prompt"] = "Ask acmecorp first."
    before = _files(repo)
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": spec, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 422
    d = r.json()["detail"]
    assert d["code"] == "publish.private_terms" and d["private_terms"] == ["AcmeCorp"]
    assert _files(repo) == before
    spec["agents"]["design"]["prompt"] = "Ask first."
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": spec, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 200, r.text


def test_moved_studio_flow_is_hidden(tmp_path):
    flows = tmp_path / "flows"
    for name in ("pipeline", "moved"):
        shutil.copytree(PIPELINE, flows / name)
    f = flows / "moved" / "flow.yaml"
    raw = yaml.safe_load(f.read_text(encoding="utf-8"))
    raw["name"] = "moved"
    raw["moved_to"] = "app/.claude/skills/moved"
    f.write_text(yaml.safe_dump(raw), encoding="utf-8")
    c = TestClient(create_app(flows, allowed_hosts=["testserver"]))
    assert [x["name"] for x in c.get("/api/flows").json()] == ["pipeline"]


def test_terminal_route_never_runs_in_tests(client, repo, monkeypatch):
    _skill(repo, "class-rules-creator",
           lambda t: t.replace("  topic: {type: text, key: true", "  species: {type: text, key: true")
           .replace("{topic}", "{species}"))
    opened = []
    monkeypatch.setattr(claude_sessions, "open_terminal_prompt",
                        lambda cwd, prompt: opened.append((cwd, prompt)))
    url = "/api/cc-flows/class-rules-creator"
    r = client.get(f"{url}/run-command", params={"inputs": json.dumps({"species": "ant"})})
    assert r.json() == {"command": "/class-rules-creator species=ant", "cwd": str(repo)}
    r = client.get(f"{url}/run-command",
                   params={"inputs": json.dumps({"species": "red ant", "notes": "", "target": 9})})
    assert r.json()["command"] == '/class-rules-creator species="red ant" target=9'
    bad = client.get(f"{url}/run-command", params={"inputs": json.dumps({"nope": "x"})})
    assert bad.status_code == 422
    assert client.post(f"{url}/terminal", headers=H,
                       json={"inputs": {"species": "ant"}}).status_code == 403
    r = client.post(f"{url}/terminal", headers=PERSON, json={"inputs": {"species": "ant"}})
    assert r.status_code == 200, r.text
    assert opened == [(str(repo), "/class-rules-creator species=ant")]


def test_validate_rules_and_read_only(client, repo):
    body = client.get("/api/cc-flows/review-loop").json()
    spec = body["spec"]
    spec["agents"]["design"]["tools"] = []
    r = client.post("/api/cc-flows/review-loop/validate", json={"spec": spec, "side": body["side"]})
    assert [p["code"] for p in r.json()["problems"]] == ["cc.view_invalid"]
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": spec, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 422 and "needs at least one tool" in r.text
    spec["agents"]["design"]["tools"] = ["workspace.read"]
    spec["edges"] = spec["edges"][1:]
    r = client.post("/api/cc-flows/review-loop/validate", json={"spec": spec, "side": body["side"]})
    assert "cc.unreachable" in [p["code"] for p in r.json()["problems"]]
    # the rules: an old section is replaced by the current one
    md = repo / ".claude/skills/review-loop/SKILL.md"
    md.write_bytes(md.read_bytes().replace(b"studio:rules v1", b"studio:rules v0"))
    assert client.get("/api/cc-flows/review-loop").json()["side"]["rules"] == "old"
    r = client.post("/api/cc-flows/review-loop/rules", headers=H)
    assert r.status_code == 200 and r.json()["stamp"]
    assert client.get("/api/cc-flows/review-loop").json()["side"]["rules"] == "ok"
    # a broken block: read-only
    md.write_bytes(md.read_bytes().replace(b"steps:", b"steps: [", 1))
    body = client.get("/api/cc-flows/review-loop").json()
    assert body["read_only"] is True
    r = client.put("/api/cc-flows/review-loop", headers=PERSON,
                   json={"spec": body["spec"], "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 409 and r.json() == {"detail": "read_only"}
    assert client.get("/api/cc-flows/nope").status_code == 404


def test_open_terminal_prompt_quotes_for_each_shell(tmp_path, monkeypatch):
    import shlex
    import shutil as sh
    import subprocess
    import sys
    opened = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: opened.append(args))
    monkeypatch.setattr(sh, "which", lambda name: f"/usr/bin/{name}")
    prompt = "/f a=\"it's here\" b=C:\\x\\"
    for plat in ("win32", "darwin", "linux"):
        monkeypatch.setattr(sys, "platform", plat)
        claude_sessions.open_terminal_prompt(str(tmp_path), prompt)
    win, mac, lin = opened
    script = base64.b64decode(win[win.index("-EncodedCommand") + 1]).decode("utf-16-le")
    assert "$p = '/f a=\"it''s here\" b=C:\\x\\'" in script and "claude $p" in script
    sh_cmd = f"cd {shlex.quote(str(tmp_path))} && claude {shlex.quote(prompt)}"
    assert sh_cmd in lin[-1]
    assert sh_cmd.replace("\\", "\\\\").replace('"', '\\"') in mac[-1]
    with pytest.raises(ValueError):
        claude_sessions.open_terminal_prompt(str(tmp_path), "/f a=x&calc")
    with pytest.raises(ValueError):
        claude_sessions.open_terminal_prompt(str(tmp_path / "missing"), "/f")
    # a `;` in the folder: wt would read the rest as another command line, so no wt
    odd = tmp_path / "a;b"
    odd.mkdir()
    monkeypatch.setattr(sys, "platform", "win32")
    opened.clear()
    claude_sessions.open_terminal_prompt(str(odd), "/f")
    assert opened[0][0] == "powershell"


def test_save_refuses_a_view_of_another_flow_or_without_side(client, repo):
    body = client.get("/api/cc-flows/review-loop").json()
    before = _files(repo)
    other = {**body["spec"], "name": "parallel"}  # a studio flow's doc under this flow's name
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": other, "side": body["side"], "base": body["stamp"]})
    assert r.status_code == 422 and "another flow" in r.text
    r = client.put("/api/cc-flows/review-loop", headers=H,
                   json={"spec": body["spec"], "base": body["stamp"]})
    assert r.status_code == 422  # no side: not a Claude Code view
    assert _files(repo) == before


NATIVE = {"Read": "workspace.read", "Glob": "workspace.glob", "Grep": "workspace.grep",
          "Edit": "workspace.edit", "Write": "workspace.write", "Bash": "workspace.bash"}


def _use(body: dict, step: str, name: str) -> dict:
    """`step` switched to agent `name` with its fields as the GET gave them (ccUseAgent)."""
    info = next(a for a in body["agents"] if a["name"] == name)
    body["spec"]["agents"][step].update(
        description=info["description"] or name, prompt=info["body"],
        tools=[NATIVE[t] for t in info["tools"]], model=info["model"])
    body["side"]["steps"][step]["agent"] = name
    return body


def _put(client, body: dict, base: dict) -> object:
    return client.put("/api/cc-flows/review-loop", headers=H, json={
        "spec": body["spec"], "side": body["side"], "base": body["stamp"], "agent_base": base})


def test_a_newly_used_agent_changed_on_disk_is_a_conflict(client, repo):
    helper = repo / ".claude/agents/helper.md"
    helper.write_bytes(b"---\nname: helper\ndescription: Helps.\ntools: Read\n---\nOld body\n")
    body = client.get("/api/cc-flows/review-loop").json()
    assert "helper" in body["agent_files"]
    base = {a["name"]: a["hash"] for a in body["agents"]}
    newer = b"---\nname: helper\ndescription: Helps.\ntools: Read\n---\nNEW body from CC\n"
    helper.write_bytes(newer)  # changed in Claude Code after the editor read it
    _use(body, "critic", "helper")  # the reviewer's case: only the switch, with the GET fields
    r = _put(client, body, base)
    assert r.status_code == 409 and r.json()["detail"] == "changed"
    disk = {a["name"]: a for a in r.json()["disk"]["agents"]}
    assert "NEW body from CC" in disk["helper"]["body"]
    assert helper.read_bytes() == newer
    # with the hash it has now, an edit goes through and the reply has the new hashes
    base["helper"] = disk["helper"]["hash"]
    body["spec"]["agents"]["critic"]["prompt"] = "Mine on top\n"
    r = _put(client, body, base)
    assert r.status_code == 200, r.text
    assert helper.read_bytes().endswith(b"---\nMine on top\n")
    assert r.json()["agent_base"]["helper"] not in (base["helper"], "-")


def test_an_agent_made_on_disk_after_the_read_is_a_conflict(client, repo):
    body = client.get("/api/cc-flows/review-loop").json()
    base = {a["name"]: a["hash"] for a in body["agents"]}
    body["side"]["steps"]["critic"]["agent"] = "fresh"  # a new agent: Save would create it
    made = b"---\nname: fresh\ndescription: Made in CC.\ntools: Read\n---\nMine.\n"
    (repo / ".claude/agents/fresh.md").write_bytes(made)
    r = _put(client, body, base)
    assert r.status_code == 409
    assert (repo / ".claude/agents/fresh.md").read_bytes() == made


def test_save_refuses_provider_models_and_studio_tools(client, repo):
    before = _files(repo)
    for field, value, code in (("model", "bedrock/claude-x", "cc.model_unknown"),
                               ("tools", ["workspace.read", "connections.http_get"],
                                "cc.tool_unknown")):
        body = client.get("/api/cc-flows/review-loop").json()
        body["spec"]["agents"]["design"][field] = value
        r = client.put("/api/cc-flows/review-loop", headers=H,
                       json={"spec": body["spec"], "side": body["side"], "base": body["stamp"]})
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, r.text
    assert _files(repo) == before


def test_a_save_returns_hashes_only_of_the_agent_files_it_wrote(client, repo):
    helper = repo / ".claude/agents/helper.md"
    helper.write_bytes(b"---\nname: helper\ndescription: Helps.\ntools: Read\n---\nOld body\n")
    body = client.get("/api/cc-flows/review-loop").json()
    base = {a["name"]: a["hash"] for a in body["agents"]}
    newer = b"---\nname: helper\ndescription: Helps.\ntools: Read\n---\nNEW body from CC\n"
    helper.write_bytes(newer)  # changed in Claude Code; the flow does not use it
    body["spec"]["agents"]["design"]["prompt"] = "An unrelated edit\n"
    r = _put(client, body, base)
    assert r.status_code == 200, r.text
    assert "helper" not in r.json()["agent_base"]  # not written: the editor keeps its GET hash
    assert "helper" in r.json()["agent_files"]
    base.update(r.json()["agent_base"])  # what the editor does (merge)
    body["stamp"] = r.json()["stamp"]
    _use(body, "critic", "helper")  # with the fields of the first GET
    r = _put(client, body, base)
    assert r.status_code == 409 and r.json()["detail"] == "changed"
    assert helper.read_bytes() == newer
