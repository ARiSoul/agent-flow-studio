"""Markdown files with YAML frontmatter that render back byte for byte.

The frontmatter is kept as raw text per key. Only ``put`` changes a key, and only that key's
lines; the BOM, the line endings, other keys, comments and the body are never touched.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from ..claude_sessions import _NoAliases

_KEY = re.compile(r"^([A-Za-z_][\w-]*):")
_FENCE = "---"


@dataclass
class Doc:
    bom: str
    eol: str
    # (key, raw text of that key's lines). A line that belongs to no key (a comment at column 0)
    # is kept with the key "".
    front: list[tuple[str, str]]
    body: str
    head: str = ""  # the opening fence line, with its line ending ("" = no frontmatter)
    tail: str = ""  # the closing fence line, with its line ending


def _split(text: str) -> list[str]:
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _continues(line: str) -> bool:
    """An indented or blank line, or a block-sequence item at column 0, continues a key."""
    bare = _bare(line)
    return line[:1] in (" ", "\t") or not bare.strip() or bare == "-" or bare[:2] in ("- ", "-\t")


def _bare(line: str) -> str:
    return line.rstrip("\r\n")


def parse(text: str) -> Doc:
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    rest = text[len(bom):]
    lines = _split(rest)
    eol = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    plain = Doc(bom, eol, [], rest)
    if not lines or _bare(lines[0]) != _FENCE:
        return plain
    close = next((i for i in range(1, len(lines)) if _bare(lines[i]).rstrip() == _FENCE), None)
    if close is None:
        return plain
    front: list[tuple[str, str]] = []
    for line in lines[1:close]:
        m = _KEY.match(line)
        if m:
            front.append((m.group(1), line))
        elif front and front[-1][0] and _continues(line):
            front[-1] = (front[-1][0], front[-1][1] + line)
        else:
            front.append(("", line))
    return Doc(bom, eol, front, "".join(lines[close + 1:]), lines[0], lines[close])


def render(doc: Doc) -> str:
    if not doc.head:
        return doc.bom + doc.body
    return doc.bom + doc.head + "".join(raw for _, raw in doc.front) + doc.tail + doc.body


def get(doc: Doc, key: str) -> str | list[Any] | None:
    for k, raw in doc.front:
        if k == key:
            value = yaml.load(raw, Loader=_NoAliases)
            if not isinstance(value, dict) or value.get(key) is None:
                return None
            v = value[key]
            return v if isinstance(v, (str, list)) else str(v)
    return None


def put(doc: Doc, key: str, value: str) -> Doc:
    dumped = yaml.safe_dump({key: value}, allow_unicode=True, width=10_000)
    new = dumped.replace("\n", doc.eol)
    front = list(doc.front)
    for i, (k, raw) in enumerate(front):
        if k == key:
            # Blank lines after the key's value stay where they were.
            parts = _split(raw)
            n = len(parts)
            while n > 1 and not parts[n - 1].strip():
                n -= 1
            keep = "".join(parts[n:])
            front[i] = (key, new + keep)
            return replace(doc, front=front)
    front.append((key, new))
    if not doc.head:  # no frontmatter yet: add one
        return replace(
            doc, front=front, head=_FENCE + doc.eol, tail=_FENCE + doc.eol,
        )
    return replace(doc, front=front)


def atomic_write(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
