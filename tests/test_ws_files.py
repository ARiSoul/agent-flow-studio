"""The assistants' read-only file tools: the workspace's roots and its own folder (the studio
folder in the studio workspace), nothing outside them, no secret files, secrets masked, text in
pieces."""
import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from agent_flow_studio import workspaces
from agent_flow_studio.editor import assistant, lib_assistant, ws_assistant, ws_files

sys.path.insert(0, str(Path(__file__).parent))
from test_learn_sessions import ws  # noqa: F401

SECRET = "sk-ant-api03-" + "a" * 40


def _call(name: str, **args):
    t = {t.name: t for t in ws_files.file_tools()}[name]
    out = asyncio.run(t.handler(args))
    text = out["content"][0]["text"]
    return out.get("is_error", False), (json.loads(text) if text.startswith("{") else text)


def _put(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode())  # the same line ends on every machine


@pytest.fixture
def game(ws):  # noqa: F811
    repo = ws.home
    _put(repo / "BACKLOG.md", "# Backlog\n- [ ] Add the boss level\n- [x] Menus\n")
    _put(repo / "docs" / "notes.md", f"Key: {SECRET}\nThe boss level has 3 phases.\n")
    _put(repo / ".env", "TOKEN=boss level\n")
    _put(repo / ".env.example", "TOKEN=\n")
    (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00boss level")
    _put(repo / "node_modules" / "x" / "readme.md", "boss level\n")
    _put(repo.parent / "outside.md", "boss level\n")
    _put(repo / ".git" / "notes.md", "boss level\n")
    _put(repo / ".claude" / "worktrees" / "agent-1" / "BACKLOG.md", "boss level\n")
    _put(repo / ".claude" / "settings.md", "boss level\n")
    _put(repo / ".agent-flow" / "notes.md", "boss level\n")  # the workspace's own folder
    with workspaces.using(ws):
        yield repo


def test_folders_are_the_roots_and_the_workspace(game, ws):  # noqa: F811
    bad, out = _call("list_files")
    assert not bad
    assert set(out["folders"]) == {"app", "docs", "workspace"}
    bad, out = _call("list_files", path="app")
    names = out["entries"]
    assert "docs/" in names and "node_modules/" in names  # nothing is left out
    assert any(e.startswith(".env (") and "not readable" in e for e in names)
    assert any(e.startswith(".env.example (") and "not readable" not in e for e in names)
    assert _call("list_files", path="workspace")[1]["folder"] == "workspace"


def test_read_in_pieces_and_masked(game, monkeypatch):
    bad, out = _call("read_file", path="app/BACKLOG.md")
    assert not bad and "Add the boss level" in out["text"] and "next_offset" not in out
    bad, out = _call("read_file", path="docs/notes.md")
    assert SECRET not in out["text"] and "3 phases" in out["text"]
    monkeypatch.setattr(ws_files, "PIECE", 10)
    out = _call("read_file", path="app/BACKLOG.md")[1]
    assert out["text"] == "# Backlog\n" and out["next_offset"] == 10
    assert _call("read_file", path="app/BACKLOG.md", offset=10)[1]["text"].startswith("- [ ]")


@pytest.mark.parametrize("path, why", [
    ("app/.env", "holds secrets"),
    ("app/logo.png", "not a text file"),
    ("app/../outside.md", "outside the folder"),
    ("docs/../../outside.md", "outside the folder"),
    ("nowhere/x.md", "no folder 'nowhere'"),
    ("app/missing.md", "no file"),
])
def test_read_refused(game, path, why):
    bad, text = _call("read_file", path=path)
    assert bad and why in text


def test_absolute_path_refused(game):
    bad, _text = _call("read_file", path="app/" + str(game.parent / "outside.md"))
    assert bad


def test_link_out_refused(game):
    try:
        os.symlink(game.parent / "outside.md", game / "link.md")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    bad, text = _call("read_file", path="app/link.md")
    assert bad and "outside" in text


def test_search(game):
    _bad, out = _call("search_files", query="BOSS LEVEL")
    hits = out["hits"]
    assert "app/BACKLOG.md:2: - [ ] Add the boss level" in hits
    assert any(h.startswith("app/node_modules/x/readme.md:1:") for h in hits)
    assert not any(".env" in h or "logo.png" in h or "outside" in h for h in hits)
    out = _call("search_files", query="boss", path="docs", pattern="*.md")[1]
    assert out["hits"] == ["docs/notes.md:2: The boss level has 3 phases."]
    out = _call("search_files", query="key", path="docs")[1]
    assert SECRET not in json.dumps(out)
    assert _call("search_files", query=" ")[0]


def test_glob(game):
    out = _call("list_files", path="app", pattern="**/*.md")[1]
    assert "app/BACKLOG.md" in out["matches"] and "app/docs/notes.md" in out["matches"]
    assert _call("list_files", path="app", pattern="../*.md")[0]


def test_studio_workspace_reads_the_studio_folder(tmp_path, monkeypatch):
    (tmp_path / "flows").mkdir()
    _put(tmp_path / "README.md", "studio\n")
    monkeypatch.setenv("FLOWS_DIR", str(tmp_path / "flows"))
    assert workspaces.current().studio
    assert set(_call("list_files")[1]["folders"]) == {"studio"}
    assert _call("read_file", path="studio/README.md")[1]["text"] == "studio\n"


def test_every_assistant_has_the_read_tools():
    from test_assistant import _load
    names = {"list_files", "read_file", "search_files"}
    for tools in (assistant.Draft(*_load()).tools(), ws_assistant.Proposals().tools(),
                  lib_assistant.Proposals(None).tools()):
        assert names <= {t.name for t in tools}


def test_git_and_worktrees_are_left_out(game):
    entries = _call("list_files", path="app")[1]["entries"]
    assert ".git/" not in entries and ".claude/" in entries
    assert _call("list_files", path="app/.claude")[1]["entries"] == ["settings.md (11 bytes)"]
    matches = _call("list_files", path="app", pattern="**/*.md")[1]["matches"]
    assert not any(".git/" in m or "worktrees" in m for m in matches)
    assert "app/.claude/settings.md" in matches
    hits = _call("search_files", query="boss level")[1]["hits"]
    assert not any(".git/" in h or "worktrees" in h for h in hits)
    assert any(h.startswith("app/.claude/settings.md:") for h in hits)
    # still readable by their path
    assert _call("read_file", path="app/.git/notes.md")[1]["text"] == "boss level\n"


def test_a_file_is_found_once(game):
    hits = _call("search_files", query="boss level")[1]["hits"]
    own = [h for h in hits if h.endswith("notes.md:1: boss level") and "agent-flow" in h
           or h.startswith("workspace/notes.md")]
    assert len(own) == 1


def test_the_audit_keeps_no_search_text():
    from agent_flow_studio.hooks import _audit_input
    for server in ("flow_builder", "workspace_builder", "library_builder"):
        out = _audit_input(f"mcp__{server}__search_files", {"query": "boss level", "path": "app"})
        assert out == {"path": "app", "query": 10}
