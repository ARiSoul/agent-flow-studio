"""The fixed "conducting rules" section of a flow's SKILL.md: text, version and upkeep."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

RULES_VERSION = 1
_OPEN = re.compile(r"^<!-- studio:rules v(\d+)\b[^\n]*-->[ \t]*\r?$", re.MULTILINE)
_CLOSE = "<!-- /studio:rules -->"


def _open_line(version: int = RULES_VERSION) -> str:
    return f"<!-- studio:rules v{version} — conducting rules, kept by the studio -->"


def rules_text() -> str:
    text = (Path(__file__).with_name("rules.md")).read_text(encoding="utf-8").rstrip("\n")
    return f"{_open_line()}\n{text}\n{_CLOSE}\n"


def _section(body: str) -> tuple[int, int, int] | None:
    """(start, end, version) of the marked section; end is after the closing line's text."""
    m = _OPEN.search(body)
    if not m:
        return None
    end = body.find(_CLOSE, m.end())
    if end < 0:
        return None
    return m.start(), end + len(_CLOSE), int(m.group(1))


def rules_state(body: str) -> Literal["ok", "old", "missing"]:
    found = _section(body)
    if found is None:
        return "missing"
    return "ok" if found[2] >= RULES_VERSION else "old"


def put_rules(body: str) -> str:
    eol = "\r\n" if "\r\n" in body else "\n"
    text = rules_text().rstrip("\n").replace("\n", eol)
    found = _section(body)
    if found is not None:
        return body[:found[0]] + text + body[found[1]:]
    lead = body[: len(body) - len(body.lstrip("\r\n"))]
    rest = body[len(lead):]
    return lead + text + eol + (eol + rest if rest else "")
