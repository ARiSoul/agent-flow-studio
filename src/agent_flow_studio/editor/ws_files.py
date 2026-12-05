"""Read-only file tools for the editor's assistants (flow, workspace, library).

They read the folders of the current workspace: each root (by its name) and the workspace's own
folder (`workspace`); in the studio's own workspace, the studio folder (`studio`, the folder that
holds `flows/`). A path is `<folder>/<relative path>`; nothing outside those folders, also not
through a link. Files of secrets (`.env`, private keys, credential files) are refused and
secret-like text is masked. Text is read in pieces; binary files are refused. Nothing is written.
"""
from __future__ import annotations

import fnmatch
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from claude_agent_sdk import tool

from .. import workspaces
from ..builder.compile import flows_dir
from ..claude_sessions import mask
from ..tools.common import err, ok

PIECE = 40_000        # characters per read
MAX_LIST = 300        # entries of a folder or matches of a pattern
MAX_HITS = 100        # search results
MAX_LINE = 240        # characters of a search result line
MAX_SEARCH_FILE = 2_000_000   # bytes: larger files are not searched
MAX_WALK = 50_000     # files looked at by one pattern or search
SEARCH_SECONDS = 15.0

STUDIO_FOLDER = "studio"
WS_FOLDER = "workspace"

# files that hold secrets: never read, listed with a note, skipped by the search
_SECRET_NAMES = {".netrc", ".pgpass", ".git-credentials", ".npmrc", ".pypirc", ".htpasswd",
                 "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials"}
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".ppk")
_EXAMPLE = re.compile(r"\.(example|sample|template|dist)$", re.IGNORECASE)


def secret_file(name: str) -> bool:
    """A file name that usually holds secrets (`.env`, a private key, credentials)."""
    n = name.lower()
    if _EXAMPLE.search(n):
        return False
    return (n == ".env" or n in _SECRET_NAMES or n.endswith(_SECRET_SUFFIXES)
            or n.startswith((".env.", "credentials.", "secrets.")))


def folders() -> dict[str, Path]:
    """The folders the assistants may read, by name."""
    ws = workspaces.current()
    if ws.studio or ws.folder is None:
        return {STUDIO_FOLDER: flows_dir().resolve().parent}
    out = {n: Path(p) for n, p in workspaces.resolved()[1].items()}
    out.setdefault(WS_FOLDER, ws.folder.resolve())
    return out


def _within(base: Path, p: Path) -> bool:
    return p == base or base in p.parents


def locate(path: str | None) -> tuple[str, Path, Path]:
    """(folder name, folder, the resolved path) of `<folder>/<relative path>`; ValueError when
    the folder is unknown or the path leaves it."""
    fs = folders()
    raw = (path or "").replace("\\", "/").strip().strip("/")
    name, _, rest = raw.partition("/")
    if name not in fs:
        raise ValueError(f"no folder {name!r}; the folders: {', '.join(sorted(fs)) or 'none'}. "
                         "A path is <folder>/<relative path>")
    base = fs[name].resolve()
    if Path(rest).is_absolute() or re.match(r"^[A-Za-z]:", rest):
        raise ValueError("give a path relative to the folder")
    p = (base / rest).resolve()
    if not _within(base, p):
        raise ValueError("that path is outside the folder")
    return name, base, p


def _rel(name: str, base: Path, p: Path) -> str:
    r = p.relative_to(base).as_posix()
    return name if r == "." else f"{name}/{r}"


def _is_text(raw: bytes) -> bool:
    return b"\x00" not in raw[:8192]


def skipped(parent: str | Path, name: str) -> bool:
    """A folder left out of listings and searches: `.git` and Claude Code's `.claude/worktrees`
    (copies of the repository). Its files can still be read by their path."""
    return name == ".git" or (name == "worktrees" and Path(parent).name == ".claude")


def _walk(start: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    """os.walk without the skipped folders (links to folders are not followed)."""
    for root, dirs, files in os.walk(start):
        dirs[:] = sorted(d for d in dirs if not skipped(root, d))
        yield root, dirs, sorted(files)


def _glob_re(pattern: str) -> re.Pattern[str]:
    """A glob over relative paths: `**/` any folders (or none), `*` and `?` within a name."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out, re.IGNORECASE)


def list_files(path: str = "", pattern: str = "") -> dict[str, Any]:
    if not path:
        fs = folders()
        return {"folders": {n: {"exists": p.is_dir()} for n, p in fs.items()},
                "note": "a path is <folder>/<relative path>"}
    name, base, d = locate(path)
    if not d.is_dir():
        raise ValueError(f"{path} is not a folder")
    if pattern:
        pat = pattern.replace("\\", "/")
        if ".." in pat.split("/"):
            raise ValueError("a pattern stays inside the folder (no '..')")
        rx = _glob_re(pat)
        found: list[str] = []
        seen, cut = 0, False
        for root, dirs, files in _walk(d):
            for n, is_dir in [*((x, True) for x in dirs), *((x, False) for x in files)]:
                seen += 1
                if seen > MAX_WALK or len(found) >= MAX_LIST:
                    cut = True
                    break
                p = Path(root) / n
                if rx.fullmatch(p.relative_to(d).as_posix()) and _within(base, p.resolve()):
                    found.append(_rel(name, base, p) + ("/" if is_dir else ""))
            if cut:
                break
        return {"folder": _rel(name, base, d), "pattern": pattern, "matches": sorted(found),
                "cut": cut}
    entries = []
    for p in sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if p.is_dir() and skipped(d, p.name):
            continue
        if len(entries) >= MAX_LIST:
            break
        try:
            if p.is_dir():
                entries.append(p.name + "/")
            else:
                note = " (secrets: not readable)" if secret_file(p.name) else ""
                entries.append(f"{p.name} ({p.stat().st_size} bytes){note}")
        except OSError:
            continue
    return {"folder": _rel(name, base, d), "entries": entries, "cut": len(entries) >= MAX_LIST}


def read_file(path: str, offset: int = 0) -> dict[str, Any]:
    name, base, f = locate(path)
    if not f.is_file():
        raise ValueError(f"no file {path}")
    if secret_file(f.name):
        raise ValueError(f"{f.name} holds secrets: it is not read")
    raw = f.read_bytes()
    if not _is_text(raw):
        raise ValueError(f"{path} is not a text file")
    text = raw.decode("utf-8", errors="replace")
    offset = max(0, int(offset or 0))
    piece = text[offset:offset + PIECE]
    end = offset + len(piece)
    out: dict[str, Any] = {"path": _rel(name, base, f), "text": mask(piece),
                           "offset": offset, "total": len(text)}
    if end < len(text):
        out["next_offset"] = end
    return out


def search_files(query: str, path: str = "", pattern: str = "") -> dict[str, Any]:
    """Lines with `query` (no case) in the files under `path` (all folders when empty) whose
    name matches `pattern` (e.g. `*.md`)."""
    q = (query or "").strip().lower()
    if not q:
        raise ValueError("say what to search for")
    if path:
        name, base, start = locate(path)
        places = [(name, base, start)]
    else:
        places = [(n, p.resolve(), p.resolve()) for n, p in folders().items() if p.is_dir()]
    hits: list[str] = []
    done: set[Path] = set()  # a file seen through two folders (the workspace inside a root)
    seen, t0, cut = 0, time.monotonic(), False
    for name, base, start in places:
        files = [start] if start.is_file() else None
        walker = ((str(start.parent), [], [start.name]),) if files else _walk(start)
        for root, _dirs, names in walker:
            for fn in names:
                if pattern and not fnmatch.fnmatch(fn.lower(), pattern.lower()):
                    continue
                seen += 1
                if (len(hits) >= MAX_HITS or seen > MAX_WALK
                        or time.monotonic() - t0 > SEARCH_SECONDS):
                    cut = True
                    break
                if secret_file(fn):
                    continue
                p = Path(root) / fn
                try:
                    rp = p.resolve()
                    if (rp in done or not _within(base, rp)
                            or rp.stat().st_size > MAX_SEARCH_FILE):
                        continue
                    done.add(rp)
                    raw = rp.read_bytes()
                except OSError:
                    continue
                if not _is_text(raw):
                    continue
                text = raw.decode("utf-8", errors="replace")
                if q not in text.lower():
                    continue
                for i, line in enumerate(text.splitlines(), 1):
                    if q in line.lower():
                        hits.append(f"{_rel(name, base, p)}:{i}: {mask(line.strip())[:MAX_LINE]}")
                        if len(hits) >= MAX_HITS:
                            break
            if cut:
                break
        if cut:
            break
    return {"query": query, "hits": hits, "cut": cut}


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or []}


_S = {"type": "string"}


def file_tools() -> list[Any]:
    """The three read tools, for an assistant's MCP server."""

    @tool("list_files", "Lists the folders you can read (no path), a folder's entries "
          "(path = <folder>/<relative path>), or with 'pattern' the matches of a glob under it "
          "(e.g. '**/*.md'). Read-only.", _schema({"path": _S, "pattern": _S}))
    async def list_files_tool(a: dict) -> dict:
        try:
            return ok(list_files(a.get("path") or "", a.get("pattern") or ""))
        except (ValueError, OSError) as e:
            return err(str(e))

    @tool("read_file", "Reads a text file of the workspace (path = <folder>/<relative path>), "
          f"{PIECE} characters at a time: give 'offset' = next_offset for the next piece. "
          "Secrets are masked; secret files are not read.",
          _schema({"path": _S, "offset": {"type": "integer"}}, ["path"]))
    async def read_file_tool(a: dict) -> dict:
        try:
            return ok(read_file(a["path"], a.get("offset") or 0))
        except (ValueError, OSError) as e:
            return err(str(e))

    @tool("search_files", "Finds the lines that have 'query' (no case) in the workspace's files: "
          "all folders, or under 'path'; 'pattern' limits the file names (e.g. '*.md'). Returns "
          f"path:line: text, at most {MAX_HITS}.",
          _schema({"query": _S, "path": _S, "pattern": _S}, ["query"]))
    async def search_files_tool(a: dict) -> dict:
        try:
            return ok(search_files(a["query"], a.get("path") or "", a.get("pattern") or ""))
        except (ValueError, OSError) as e:
            return err(str(e))

    return [list_files_tool, read_file_tool, search_files_tool]
