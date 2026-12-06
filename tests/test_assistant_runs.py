"""The assistants read runs (read only) and take attached files (images, PDFs, text)."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_flow_studio.config import settings
from agent_flow_studio.editor import assistant, chat_files, run_reader
from agent_flow_studio.editor import runner as runner_mod
from agent_flow_studio.editor.server import create_app
from tests.conftest import PIPELINE

H = {"X-Flow-Editor": "1"}
SAME = {**H, "Sec-Fetch-Site": "same-origin"}
SECRET = "sk-ant-api03-" + "a1B2" * 12
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def _run(runs: Path, rid: str, flow: str, failed: bool = True) -> None:
    d = runs / rid
    (d / "io").mkdir(parents=True)
    ev = [
        {"run": "r1", "i": 0, "ts": 100.0, "type": "start", "flow": flow, "input": rid,
         "mode": "full", "execution": "graph", "model": None},
        {"run": "r1", "i": 1, "ts": 100.5, "type": "delegate", "agent": "reader", "task": "read"},
        {"run": "r1", "i": 2, "ts": 101.0, "type": "tool", "agent": "reader", "tool": "Read",
         "detail": "src/a.py"},
        {"run": "r1", "i": 3, "ts": 102.0, "type": "tool_error", "agent": "reader",
         "tool": "Read", "error": f"denied with token {SECRET}"},
    ]
    if failed:
        ev += [{"run": "r1", "i": 4, "ts": 103.0, "type": "agent_done", "agent": "reader",
                "error": True, "message": "CLIConnectionError: boom"},
               {"run": "r1", "i": 5, "ts": 103.1, "type": "end", "status": "error",
                "message": "agent reader: CLIConnectionError: boom"}]
    else:
        ev += [{"run": "r1", "i": 4, "ts": 103.0, "type": "agent_done", "agent": "reader"},
               {"run": "r1", "i": 5, "ts": 103.1, "type": "end", "status": "done"}]
    (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev), encoding="utf-8")
    (d / "io" / "reader.json").write_text(json.dumps({"summary": "x" * 900}), encoding="utf-8")


@pytest.fixture
def runs(tmp_path):
    r = tmp_path / "runs"
    _run(r, "pipeline-1", "pipeline")
    _run(r, "other-1", "other", failed=False)
    return r


def test_a_run_reads_as_steps_with_their_errors_masked(runs):
    out = run_reader.read_run(None, "pipeline-1", {"pipeline"})
    assert out["status"] == "error" and out["flow"] == "pipeline"
    step = out["steps"]["reader"]
    assert step["state"] == "failed" and "boom" in step["error"] and step["tools"] == 1
    assert SECRET not in json.dumps(out) and "[secret removed]" in step["tool_errors"][0]


def test_a_step_log_is_read_in_pieces_with_its_outputs(runs, monkeypatch):
    monkeypatch.setattr(run_reader, "PIECE", 60)
    out = run_reader.read_run(None, "pipeline-1", None, step="reader")
    assert out["log"].startswith("+0.5s started") and out["more"]
    assert len(out["outputs"]["summary"]) <= run_reader.MAX_VALUE
    rest = run_reader.read_run(None, "pipeline-1", None, step="reader",
                               offset=out["next_offset"])
    assert "FAILED" in out["log"] + rest["log"]


def test_the_flow_assistant_reads_only_its_flows_runs(runs):
    with pytest.raises(ValueError, match="another flow"):
        run_reader.read_run(None, "other-1", {"pipeline"})
    with pytest.raises(ValueError, match="no run"):
        run_reader.read_run(None, "../secrets", None)
    listed = run_reader.list_runs(runner_mod.Runner(), {"pipeline"})
    assert [r["run_id"] for r in listed] == ["pipeline-1"]
    assert listed[0]["failed"] == "reader"
    every = run_reader.list_runs(runner_mod.Runner(), None)
    assert {r["run_id"] for r in every} == {"pipeline-1", "other-1"}


def test_the_tools_answer_through_the_mcp_handlers(runs):
    tools = {t.name: t for t in run_reader.run_tools(runner_mod.Runner(), {"pipeline"})}
    assert set(tools) == run_reader.READ_ONLY
    got = asyncio.run(tools["view_run"].handler({"run_id": "other-1"}))
    assert got.get("is_error")
    got = asyncio.run(tools["view_run_file"].handler({"run_id": "pipeline-1"}))
    assert not got.get("is_error")


def test_a_cli_that_does_not_start_is_a_setup_hint():
    from agent_flow_studio.editor.runs.model import error_hint
    assert error_hint("CLINotFoundError: Claude Code not found at: C:/x/claude.exe") == "cli"
    assert error_hint("FileNotFoundError: [WinError 206] name too long") == "cli"
    assert error_hint("Not logged in · Please run /login") == "auth"
    assert error_hint("ValueError: bad input") is None


# --- attachments ------------------------------------------------------------------------------
def test_the_type_comes_from_the_bytes():
    assert chat_files.kind_of(PNG) == "image/png"
    assert chat_files.kind_of(b"%PDF-1.7 ...") == "application/pdf"
    assert chat_files.kind_of("olá log\n".encode()) == "text/plain"
    with pytest.raises(chat_files.FileError):
        chat_files.kind_of(b"\x00\x01\x02binary")
    assert chat_files.label("C:\\x\\..\\evil<>.log") == "evil_.log"


def test_files_become_content_blocks_and_text_is_masked():
    img = chat_files.save("pipeline", "abcdef012345", "shot.png", PNG)
    log = chat_files.save("pipeline", "abcdef012345", "run.log", f"key {SECRET}\n".encode())
    blocks = chat_files.blocks("pipeline", "abcdef012345", [img["file"], log["file"]])
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/png"
    assert "shot.png" in blocks[1]["text"]
    assert "run.log" in blocks[2]["text"] and SECRET not in blocks[2]["text"]
    with pytest.raises(chat_files.FileError):
        chat_files.blocks("pipeline", "abcdef012345", ["../x.png"])
    with pytest.raises(chat_files.FileError):
        chat_files.blocks("pipeline", "abcdef012345", [img["file"]] * 6)
    with pytest.raises(chat_files.FileError, match="larger"):
        chat_files.save("pipeline", "abcdef012345", "big.log", b"a" * (chat_files.MAX_BYTES + 1))


def test_a_turn_with_files_is_one_user_message_with_blocks():
    assert chat_files.user_turn("hi", None) == "hi"

    async def take():
        return [m async for m in chat_files.user_turn("hi", [{"type": "text", "text": "f"}])]
    (msg,) = asyncio.run(take())
    assert msg["type"] == "user"
    assert [b["text"] for b in msg["message"]["content"]] == ["f", "hi"]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(PIPELINE.parent, allowed_hosts=["testserver"]))


def test_attach_serve_send_and_delete(client, runs, monkeypatch):
    url = "/api/chats/pipeline/abcdef012345/files?name=shot.png"
    assert client.put(url, content=PNG, headers=H).status_code == 403  # not from the page
    assert client.put(url, content=b"\x00\x01bin", headers=SAME).status_code == 422
    info = client.put(url, content=PNG, headers=SAME).json()
    got = client.get(f"/api/chats/pipeline/abcdef012345/files/{info['file']}")
    assert got.content == PNG and got.headers["content-type"] == "image/png"
    assert "sandbox" in got.headers["content-security-policy"]

    seen = {}

    async def fake(*, prompt, options):
        seen["prompt"] = [m async for m in prompt] if not isinstance(prompt, str) else prompt
        seen["tools"] = options.allowed_tools
        return
        yield

    monkeypatch.setattr(assistant, "query", fake)
    spec = {"name": "pipeline", "title": "P", "agents": {}}
    r = client.post("/api/assist", headers=H, json={
        "flow": "pipeline", "message": "why?", "spec": spec, "chat_id": "abcdef012345",
        "files": [info["file"]], "run": {"id": "pipeline-1", "step": "reader"}})
    assert r.status_code == 200
    content = seen["prompt"][0]["message"]["content"]
    assert content[0]["type"] == "image"
    assert "[Run attached: pipeline-1, step reader" in content[-1]["text"]
    assert "mcp__flow_builder__view_run" in seen["tools"]
    bad = client.post("/api/assist", headers=H, json={
        "flow": "pipeline", "message": "x", "spec": spec, "files": [info["file"]]})
    assert bad.status_code == 422  # files need the conversation

    client.put("/api/chats/pipeline/abcdef012345", headers=H, json={"items": []})
    client.delete("/api/chats/pipeline/abcdef012345", headers=H)
    assert not chat_files.folder("pipeline", "abcdef012345").exists()
    assert settings.runs_dir  # the safety net kept everything in tmp_path
