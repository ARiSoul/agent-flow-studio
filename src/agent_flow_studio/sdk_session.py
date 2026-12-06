"""SDK sessions whose system prompt never goes on the command line when it is long.

The SDK passes a text system prompt as `--system-prompt <text>`. Windows refuses a command line
over 32,767 characters (WinError 206), and the SDK reports that as "Claude Code not found". A long
prompt is written to `runs/.prompts/<hash>.md` instead and given as `--system-prompt-file` (the
SDK's `{"type": "file"}`). The options keep their text (fingerprints, tests); only the copy that
starts the session points at the file. Files are named by their content (one per prompt) and the
ones not used for `KEEP_DAYS` are removed when a new one is written.
"""
from __future__ import annotations

import hashlib
import os
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions

from .config import settings

INLINE_MAX = 8_000  # characters: a longer system prompt goes to a file
KEEP_DAYS = 7


def prompts_dir() -> Path:
    """Absolute: the CLI runs in the agent's workspace (its `cwd`), not in the studio's folder."""
    return (settings.runs_dir / ".prompts").resolve()


def _prune(folder: Path, keep: Path) -> None:
    old = time.time() - KEEP_DAYS * 86_400
    for f in folder.glob("*.md"):
        try:
            if f != keep and f.stat().st_mtime < old:
                f.unlink()
        except OSError:
            pass


def prompt_file(text: str) -> Path:
    """The file holding this prompt (written once; touched when used again)."""
    folder = prompts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}.md"
    if path.exists():
        os.utime(path)
        return path
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)
    _prune(folder, path)
    return path


def session_options(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
    """The options a session starts with: a long text prompt becomes a prompt file."""
    sp = options.system_prompt
    if isinstance(sp, str) and len(sp) > INLINE_MAX:
        return replace(options, system_prompt={"type": "file", "path": str(prompt_file(sp))})
    return options


async def query(*, prompt: Any, options: ClaudeAgentOptions | None = None,
                **kw: Any) -> AsyncIterator[Any]:
    """`claude_agent_sdk.query` with `session_options` applied."""
    opts = session_options(options) if options is not None else None
    async for msg in claude_agent_sdk.query(prompt=prompt, options=opts, **kw):
        yield msg
