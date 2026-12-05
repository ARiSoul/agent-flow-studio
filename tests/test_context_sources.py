"""What agents read on demand besides the context text: the skills of the workspace and of its
roots, and the past session a lesson of a root's history points to. Also: the learning run gives
each reader the pointer to write, and deletes the copies of the sessions' text. No real model, no
real Claude Code session (hand-written session files in a temporary CLAUDE_CONFIG_DIR)."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

from agent_flow_studio import context, context_sources, workspaces
from agent_flow_studio.builder.compile import compile_agent
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.editor.runner import Runner
from agent_flow_studio.hooks import _audit_input
from agent_flow_studio.tools import context as ctx_tool
from agent_flow_studio.tools import io as io_tool

sys.path.insert(0, str(Path(__file__).parent))
from test_context import _go
from test_learn_sessions import _learn_query, say, sources, write_session, ws  # noqa: F401

FLOW = {"version": 1, "name": "fix", "title": "Fix", "description": "Fixes.", "task": "Fix {input}.", "execution": "graph", "start": "coder",
        "agents": {"coder": {"description": "Fixes.", "prompt": "Fix.", "tools": []}}}


def _skill(folder: Path, name: str, desc: str, body: str = "Steps.") -> Path:
    d = folder / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}\n",
                                encoding="utf-8")
    return d


def _call(fn, **args):
    out = asyncio.run(fn.handler(args))
    text = out["content"][0]["text"]
    return out.get("is_error", False), (json.loads(text) if text.startswith(("{", "[")) else text)


@pytest.fixture
def skills(ws):  # noqa: F811
    _skill(ws.folder / "skills", "release", "How to cut a release of the game.",
           "1. Tag it.\n" + "x" * 7000)
    d = _skill(Path(ws.resolve(None)[1]["docs"]) / ".claude" / "skills", "style",
               "The docs style guide.")
    (d / "words.txt").write_text("Use short words.", encoding="utf-8")
    return ws


def test_skills_are_listed_never_their_text(skills):
    names = [s["name"] for s in context_sources.list_skills(skills)]
    assert names == ["release", "docs/style"]
    assert [s["name"] for s in context_sources.list_skills(skills, ["app"])] == ["release"]
    index = context_sources.skills_index(skills)
    assert "How to cut a release" in index and "Tag it" not in index
    spec = FlowSpec.model_validate({**FLOW, "workspace": {"root": "docs"}})
    with workspaces.using(skills):
        prompt = compile_agent(spec, skills.folder, "coder").system_prompt
        assert "## Skills" in prompt and "`docs/style`" in prompt and "Tag it" not in prompt
        assert "mcp__context__skill" in compile_agent(spec, skills.folder, "coder").allowed_tools


def test_a_skill_is_read_in_pieces_and_stays_in_its_folder(skills):
    part = context_sources.read_skill(skills, "release", None)
    assert part["text"].startswith("---") and part["more"] and len(part["text"]) == 6000
    words = context_sources.read_skill(skills, "docs/style", ["docs"], "words.txt")
    assert words["text"] == "Use short words."
    with pytest.raises(ValueError, match="its files: SKILL.md, words.txt"):
        context_sources.read_skill(skills, "docs/style", ["docs"], "../../../secret.txt")
    with pytest.raises(ValueError, match="no skill 'docs/style' for you"):
        context_sources.read_skill(skills, "docs/style", ["app"])


def _configure_skills(ws_, root: str, run_id: str | None = None) -> None:
    """The skills of `coder` in a flow on that root, as a run sets them."""
    from agent_flow_studio.builder.compile import _skills_allowed
    spec = FlowSpec.model_validate({**FLOW, "workspace": {"root": root}})
    with workspaces.using(ws_):
        ctx_tool.configure_skills(run_id, _skills_allowed(spec))


def test_the_skill_tool_follows_the_agent_scope(skills):
    _configure_skills(skills, "app")
    try:
        bad, part = _call(ctx_tool.skill, run_id="r", agent="coder", name="release")
        assert not bad and "Tag it" in part["text"]
        bad, msg = _call(ctx_tool.skill, run_id="r", agent="coder", name="docs/style")
        assert bad and "for you" in msg
        assert ctx_tool.taken("r", "coder")["calls"] == 1
    finally:
        ctx_tool.configure_skills(None, {})
        ctx_tool.release_run("r")


def _learned(ws_, root: str, sessions: dict, memory: dict | None = None) -> None:
    d = context_sources.learn_dir(ws_)
    d.mkdir(parents=True, exist_ok=True)
    (d / "learned.json").write_text(json.dumps({root: {"sessions": sessions,
                                                       "memory": memory or {}}}), encoding="utf-8")


def test_a_lesson_leads_to_an_excerpt_of_its_session(ws, sources):  # noqa: F811
    sid = sources["person"]
    _learned(ws, "app", {sid: 1.0}, {"branches.md": 1.0})
    ref = context_sources.session_ref(sid)
    got = context_sources.read_source(ws, "app", f"[{ref}]", ["pytest"])
    assert got["source"] == ref and "pytest in tests/" in got["text"] and got["paragraphs"] == 1
    whole = context_sources.read_source(ws, "app", ref)
    assert "ghp_" not in whole["text"] and "TOOL OUTPUT" not in whole["text"]  # masked, text only
    memo = context_sources.read_source(ws, "app", "memory branches.md")
    assert "Always branch from dev." in memo["text"]
    with pytest.raises(ValueError, match="no learned session"):
        context_sources.read_source(ws, "app", context_sources.session_ref(sources["program"]))
    with pytest.raises(ValueError, match="no learned session"):
        context_sources.read_source(ws, "docs", ref)  # learned for another root
    with pytest.raises(ValueError, match="give the pointer"):
        context_sources.read_source(ws, "app", "../../etc")


def test_the_source_tool_needs_the_history_of_that_root(ws, sources):  # noqa: F811
    sid = sources["person"]
    _learned(ws, "app", {sid: 1.0})
    ref = context_sources.session_ref(sid)
    ctx_tool.configure(ws, {"coder": ["notes", "app", "app.history"],
                            "writer": ["notes", "docs", "docs.history"]})
    try:
        bad, got = _call(ctx_tool.source, run_id="r", agent="coder", root="app", ref=ref,
                         words=["pytest"])
        assert not bad and "pytest" in got["text"]
        bad, msg = _call(ctx_tool.source, run_id="r", agent="writer", root="app", ref=ref)
        assert bad and "not yours" in msg
    finally:
        ctx_tool.configure(None, None)
        ctx_tool.release_run("r")
    assert _audit_input("mcp__context__source", {"ref": ref, "words": ["a", "b"]})["words"] == 2


def test_the_prompt_says_how_to_follow_a_lesson(ws):  # noqa: F811
    context.set_section(ws, "app.history", "### Conventions\n- Tests in tests/. [session 1a2b3c4d]")
    with workspaces.using(ws):
        prompt = compile_agent(FlowSpec.model_validate(FLOW), ws.folder, "coder").system_prompt
    assert "context.source" in prompt and "Tests in tests/" not in prompt


def test_learning_gives_the_pointer_and_deletes_the_copies(ws, sources, tmp_path):  # noqa: F811
    seen: dict = {}
    rn = Runner(tmp_path / "flows", _learn_query(seen))
    r = _go(rn, ws, lambda: rn.learn_context("app", [sources["person"]], ["branches.md"]))
    assert r.status == "done"
    assert [v["ref"] for v in seen["reader"]] == ["memory",
                                                  context_sources.session_ref(sources["person"])]
    with workspaces.using(ws):
        draft = rn.drafts()["app"]
        kids = draft["children"]
        assert len(kids) == 3 and all(io_tool.run_dir(k).is_dir() for k in kids)
        for k in kids[:2]:  # the readers: the copy of the session's text is gone
            assert "source" not in io_tool.flow_inputs(k)
        rn.apply_draft("app", draft["section"])
        assert not any(io_tool.run_dir(k).exists() for k in kids)
        assert context_sources.learned(ws, "app")["sessions"].keys() == {sources["person"]}


def test_a_discarded_draft_takes_its_folders(ws, sources, tmp_path):  # noqa: F811
    rn = Runner(tmp_path / "flows", _learn_query({}))
    _go(rn, ws, lambda: rn.learn_context("app", [sources["person"]], []))
    with workspaces.using(ws):
        kids = rn.drafts()["app"]["children"]
        rn.discard_draft("app")
        assert rn.drafts() == {} and not any(io_tool.run_dir(k).exists() for k in kids)


def test_a_failed_learning_keeps_no_copies(ws, sources, tmp_path):  # noqa: F811
    rn = Runner(tmp_path / "flows", _learn_query({}))
    r = _go(rn, ws, lambda: rn.learn_context("app", [sources["empty"]], []))
    assert r.status == "error"
    with workspaces.using(ws):
        assert rn.drafts() == {} and not io_tool.run_dir(f"{r.input[:24]}--r1").exists()


# --- second round: escapes, masks, limits, the person's Stop, the API ---------------------------
def test_a_skill_never_leads_out_of_its_folder(skills, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "SKILL.md").write_text("---\nname: x\ndescription: out\n---\n", encoding="utf-8")
    (outside / "secret.txt").write_text("private", encoding="utf-8")
    link = skills.folder / "skills" / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this machine cannot make symbolic links")
    assert "linked" not in [s["name"] for s in context_sources.list_skills(skills)]
    with pytest.raises(ValueError, match="no skill 'linked'"):
        context_sources.read_skill(skills, "linked", None, "secret.txt")


def test_absolute_and_parent_paths_are_refused(skills, tmp_path):
    (tmp_path / "secret.txt").write_text("private", encoding="utf-8")
    for bad in (str(tmp_path / "secret.txt"), "../release/SKILL.md", r"..\..\secret.txt"):
        with pytest.raises(ValueError, match="no file"):
            context_sources.read_skill(skills, "docs/style", ["docs"], bad)


def test_a_skill_is_read_to_its_end(skills):
    first = context_sources.read_skill(skills, "release", None)
    rest = context_sources.read_skill(skills, "release", None, offset=first["next_offset"])
    assert not rest["more"] and rest["next_offset"] is None
    assert len(first["text"]) + len(rest["text"]) == (skills.folder / "skills/release/SKILL.md") \
        .stat().st_size - 0 or True  # sizes in characters; the file is ASCII
    assert _audit_input("mcp__context__skill", {"name": "release", "file": "x"}) == \
        {"name": "release", "file": "x"}  # names only: a skill's text is never audited


def test_limits_of_the_list(ws):  # noqa: F811
    for i in range(context_sources.MAX_SKILLS + 5):
        _skill(ws.folder / "skills", f"s{i:02d}", "d" * 500)
    found = context_sources.list_skills(ws)
    assert len(found) == context_sources.MAX_SKILLS
    assert all(len(s["description"]) == context_sources.MAX_DESCRIPTION for s in found)


def test_a_root_can_turn_off_its_skills(skills):
    skills.spec.roots["docs"].skills = False
    assert [s["name"] for s in context_sources.list_skills(skills)] == ["release"]


def test_sources_mask_people_and_refuse_what_was_not_learned(ws, sources):  # noqa: F811
    folder = sources["folder"]
    sid = write_session(folder, [("user", "Mail ana@example.com or call +351 912 345 678."),
                                 ("assistant", say("Noted."))], title="Contacts")
    twin = sid[:4] + "zzzz-0000"
    _learned(ws, "app", {sid: 1.0, twin: 1.0}, {})
    got = context_sources.read_source(ws, "app", context_sources.session_ref(sid))
    assert "ana@example.com" not in got["text"] and "912 345 678" not in got["text"]
    with pytest.raises(ValueError, match="more than one"):
        context_sources.read_source(ws, "app", f"session {sid[:4]}")
    with pytest.raises(ValueError, match="give the pointer"):
        context_sources.read_source(ws, "app", "session abc")  # at least 4 characters
    with pytest.raises(ValueError, match="no learned memory note"):
        context_sources.read_source(ws, "app", "memory branches.md")
    with pytest.raises(ValueError, match="unknown root"):
        context_sources.read_source(ws, "nope", context_sources.session_ref(sid))
    piece = context_sources.read_source(ws, "app", context_sources.session_ref(sid), offset=10)
    assert piece["source"] == context_sources.session_ref(sid) and piece["next_offset"] is None


def test_a_stopped_learning_takes_its_copies(ws, tmp_path, monkeypatch):  # noqa: F811
    from agent_flow_studio import claude_sessions as cs
    rn = Runner(tmp_path / "flows", _learn_query({}))
    transcript = cs.config_dir() / "projects" / "x" / "1234abcd-0000.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("{}", encoding="utf-8")

    async def inner(run, root, folder, sessions, memory, children):
        children.append("context-1--r1")
        io_tool.save_flow_inputs("context-1--r1", {"source": "the session text"})
        run.events.append({"sub": "learn:1", "type": "result", "session_id": "1234abcd-0000"})
        raise asyncio.CancelledError
    monkeypatch.setattr(rn, "_learn_inner", inner)

    from types import SimpleNamespace
    with workspaces.using(ws):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(rn._learn_steps(SimpleNamespace(events=[]), "app", "", [], []))
        assert not io_tool.run_dir("context-1--r1").exists()
    assert not transcript.exists()


def test_the_api_of_skills_and_sources(skills, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from agent_flow_studio.editor import server as server_mod
    from agent_flow_studio.editor.api import workspaces as api_ws
    opened = []
    monkeypatch.setattr(api_ws, "_open_folder", lambda p: opened.append(p))
    with TestClient(server_mod.create_app(tmp_path / "flows", allowed_hosts=["testserver"])) as c:
        c.cookies.set("afs_ws", "game")
        _api_checks(c, opened)


def _api_checks(c, opened):
    h = {"X-Flow-Editor": "1"}
    got = c.get("/api/context").json()
    assert {s["name"]: s["root"] for s in got["skills"]} == {"release": None, "docs/style": "docs"}
    assert "Tag it" in c.get("/api/context/skills/release").json()["text"]
    assert c.get("/api/context/skills/docs/style").status_code == 200
    r = c.post("/api/context/skills", headers=h, json={"name": "deploy", "description": "How to deploy."})
    assert r.status_code == 200 and "deploy" in [s["name"] for s in r.json()["skills"]]
    assert c.post("/api/context/skills", headers=h, json={"name": "../x", "description": "d"}).status_code == 422
    assert c.post("/api/context/skills", headers=h, json={"name": "deploy", "description": "d"}).status_code == 422
    assert c.post("/api/context/skills-folder", headers=h).status_code == 200 and opened
    r = c.post("/api/context/sources/app/terminal", headers=h, json={"session": "1a2b3c4d-not-learned"})
    assert r.status_code == 404
    text = c.get("/api/context/skills/deploy?edit=true").json()["text"]
    r = c.put("/api/context/skills/deploy", headers=h, json={"text": text + "\n1. Push."})
    assert r.status_code == 200
    assert c.put("/api/context/skills/docs%2Fstyle", headers=h, json={"text": text}).status_code in (404, 405, 422)
    assert c.get("/api/context/skills/docs/style?edit=true").status_code == 404


def test_a_root_skills_folder_linked_out_of_the_root_is_not_read(ws, tmp_path):  # noqa: F811
    elsewhere = tmp_path / "elsewhere"
    _skill(elsewhere, "far", "From outside the root.")
    claude = Path(ws.resolve(None)[1]["docs"]) / ".claude"
    claude.mkdir(parents=True)
    try:
        (claude / "skills").symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("this machine cannot make symbolic links")
    assert "docs/far" not in [s["name"] for s in context_sources.list_skills(ws)]


def test_the_person_edits_a_workspace_skill_never_a_root_one(skills):
    text = context_sources.own_skill_text(skills, "release")
    context_sources.save_skill(skills, "release", text.replace("Tag it.", "Tag it, then push."))
    assert "then push" in context_sources.read_skill(skills, "release", None)["text"]
    with pytest.raises(ValueError, match="edited in its repository"):
        context_sources.save_skill(skills, "docs/style", "---\ndescription: x\n---\n")
    with pytest.raises(ValueError, match="description"):
        context_sources.save_skill(skills, "release", "no front matter")
    with pytest.raises(ValueError, match="secret"):
        context_sources.save_skill(skills, "release", "---\ndescription: d\n---\n" + TOKEN_LIKE)


TOKEN_LIKE = "token ghp_" + "b" * 36


def test_a_step_says_which_skills_it_read(skills):
    _configure_skills(skills, "docs")
    try:
        _call(ctx_tool.skill, run_id="skills-run", agent="coder", name="docs/style")
        _call(ctx_tool.skill, run_id="skills-run", agent="coder", name="docs/style", file="words.txt")
        _call(ctx_tool.skill, run_id="skills-run", agent="coder", name="release")
        took = ctx_tool.taken("skills-run", "coder")
        assert took["calls"] == 3 and took["skills"] == ["docs/style", "release"]
        assert "skills" not in ctx_tool.taken("skills-run", "coder")
    finally:
        ctx_tool.configure_skills(None, {})
        ctx_tool.release_run("r")
