"""Long system prompts go to a file (Windows refuses command lines over 32,767 characters)."""
import asyncio
import os
import time
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from agent_flow_studio import sdk_session


def _run(opts, monkeypatch):
    seen = {}

    async def fake(*, prompt, options=None, **kw):
        seen["options"] = options
        yield "msg"

    monkeypatch.setattr(sdk_session.claude_agent_sdk, "query", fake)

    async def go():
        return [m async for m in sdk_session.query(prompt="hi", options=opts)]

    assert asyncio.run(go()) == ["msg"]
    return seen["options"]


def test_a_short_prompt_stays_inline(monkeypatch):
    opts = ClaudeAgentOptions(system_prompt="short")
    assert _run(opts, monkeypatch).system_prompt == "short"


def test_a_long_prompt_goes_to_a_file_with_the_same_text(monkeypatch):
    text = "line é\n" * 6_000  # 42,000 characters: over the Windows command line limit
    opts = ClaudeAgentOptions(system_prompt=text, model="sonnet")
    sent = _run(opts, monkeypatch)
    assert sent.system_prompt["type"] == "file"
    path = sent.system_prompt["path"]
    assert Path(path).read_bytes().decode("utf-8") == text
    assert sent.model == "sonnet"
    assert opts.system_prompt == text  # the options keep their text (fingerprints)
    again = _run(opts, monkeypatch)
    assert again.system_prompt["path"] == path
    assert len(list(sdk_session.prompts_dir().glob("*.md"))) == 1


def test_old_prompt_files_are_removed(monkeypatch):
    old = sdk_session.prompt_file("a" * 9_000)
    week = time.time() - 8 * 86_400
    os.utime(old, (week, week))
    new = sdk_session.prompt_file("b" * 9_000)
    assert new.exists() and not old.exists()


def test_the_prompt_file_path_is_absolute_with_a_relative_runs_folder(monkeypatch, tmp_path):
    """The CLI starts in the agent's workspace: a relative path would point inside that folder."""
    from dataclasses import replace

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sdk_session, "settings", replace(sdk_session.settings, runs_dir=Path("runs")))
    opts = ClaudeAgentOptions(system_prompt="x" * 9_000, cwd="C:/elsewhere")
    path = Path(_run(opts, monkeypatch).system_prompt["path"])
    assert path.is_absolute() and path.is_file()
