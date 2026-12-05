"""What the agents of a workspace may read on demand besides the context text (read-only).

- **Skills**: know-how in the Claude Code skill format (`<name>/SKILL.md` with a `name` and a
  `description` in its front matter, plus its own files). The workspace's own skills live in
  `<workspace folder>/skills/`; a root's skills are the ones it already has for Claude Code
  (`<root>/.claude/skills/`, named `<root>/<skill>`). The prompt only lists them (name and
  description); an agent reads one with `context.skill`. Nothing in a skill is ever run.
- **Sources of the history**: each lesson of a root's history ends with a pointer to the past
  Claude Code session (or memory note) it came from (`[session 1a2b3c4d]`, `[memory x.md]`). An
  agent reads an excerpt of that source with `context.source`, so the history stays short and the
  detail stays where it is. Only sources learned for that root on this machine can be read.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import claude_sessions, workspaces
from .config import settings

SKILLS_DIR = "skills"
ROOT_SKILLS = Path(".claude") / "skills"
SKILL_FILE = "SKILL.md"
MAX_SKILLS = 300
MAX_DESCRIPTION = 200
MAX_FILE = 500_000
PIECE = 6_000
EXCERPT = 4_000
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_REF = re.compile(r"^\s*\[?\s*(session|memory)\s+([^\]\s]{4,80})\s*\]?\s*$", re.IGNORECASE)


# --- skills ------------------------------------------------------------------------------------
def _skill_dirs(ws: workspaces.Workspace, roots: list[str] | None) -> list[tuple[str, Path]]:
    """(prefix, folder of skills): the workspace's own, then each root's Claude Code skills."""
    if ws.studio or ws.spec is None:
        return []
    out: list[tuple[str, Path]] = []
    if ws.folder is not None:
        out.append(("", ws.folder / SKILLS_DIR))
    paths = ws.resolve(None)[1]
    for r, spec in ws.spec.roots.items():
        if (roots is None or r in roots) and paths.get(r) and spec.skills:
            folder = Path(paths[r]) / ROOT_SKILLS
            if not folder.exists() or _within(Path(paths[r]), folder):  # a link out of the root: no
                out.append((f"{r}/", folder))
    return out


def _within(base: Path, path: Path) -> bool:
    try:
        return base.resolve() in path.resolve().parents
    except OSError:
        return False


def list_skills(ws: workspaces.Workspace, roots: list[str] | None = None) -> list[dict[str, Any]]:
    """The skills an agent with these roots can read: {name, description, chars}."""
    found: list[dict[str, Any]] = []
    for prefix, folder in _skill_dirs(ws, roots):
        if not folder.is_dir():
            continue
        for d in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            f = d / SKILL_FILE
            if not (_NAME.fullmatch(d.name) and f.is_file() and _within(folder, f)):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")[:MAX_FILE]
            except OSError:
                continue
            meta = claude_sessions._frontmatter(text)
            desc = " ".join(str(meta.get("description") or "").split())[:MAX_DESCRIPTION]
            found.append({"name": prefix + d.name, "description": masked(desc),
                          "chars": len(text), "root": prefix[:-1] or None, "folder": str(d)})
            if len(found) >= MAX_SKILLS:
                return found
    return found


def skills_index(ws: workspaces.Workspace, roots: list[str] | None = None) -> str:
    """The lines of the prompt that say which skills there are (never their text)."""
    lines = [f"- `{s['name']}` ({s['chars']} chars): {s['description'] or 'no description'}"
             for s in list_skills(ws, roots)]
    return "\n".join(lines)


def read_skill(ws: workspaces.Workspace, name: str, roots: list[str] | None,
               file: str | None = None, offset: int = 0) -> dict[str, Any]:
    """A skill's SKILL.md (or one of its own text files), a piece of at most PIECE characters."""
    for prefix, folder in _skill_dirs(ws, roots):
        if not name.startswith(prefix) or not _NAME.fullmatch(name[len(prefix):]):
            continue
        d = folder / name[len(prefix):]
        f = d / (file or SKILL_FILE)
        if not ((d / SKILL_FILE).is_file() and _within(folder, d / SKILL_FILE)):
            continue
        if not (_within(d, f) and _within(folder, f)) or not f.is_file():
            files = sorted(str(p.relative_to(d)).replace("\\", "/") for p in d.rglob("*")
                           if p.is_file() and _within(d, p) and _within(folder, p))[:50]
            raise ValueError(f"no file {file!r} in the skill {name!r}; its files: "
                             + ", ".join(files))
        raw = f.read_bytes()[:MAX_FILE]
        if b"\x00" in raw[:4096]:
            raise ValueError(f"{file} is not a text file")
        text = raw.decode("utf-8", errors="replace")
        return _piece(text, offset, PIECE, skill=name, file=file or SKILL_FILE)
    names = ", ".join(s["name"] for s in list_skills(ws, roots)) or "none"
    raise ValueError(f"no skill {name!r} for you; the skills: {names}")


def masked(text: str) -> str:
    """Secret-like text, emails and phone numbers masked (what an agent may be given)."""
    from .connections.actions import redact
    return redact(claude_sessions.mask(text), ["email", "phone"])


def new_skill(ws: workspaces.Workspace, name: str, description: str) -> Path:
    """A new skill of the workspace (the person, from the editor): a SKILL.md to fill in."""
    if ws.studio or ws.folder is None:
        raise ValueError("the studio's own workspace has no skills: open a workspace")
    if not _NAME.fullmatch(name or ""):
        raise ValueError("a skill name has letters, digits, '-', '_' or '.' (at most 64)")
    desc = " ".join((description or "").split())[:MAX_DESCRIPTION]
    if not desc:
        raise ValueError("say in one line when an agent should read it")
    d = ws.folder / SKILLS_DIR / name
    if d.exists():
        raise ValueError(f"there is already a skill {name!r}")
    d.mkdir(parents=True)
    (d / SKILL_FILE).write_text(
        f"---\nname: {name}\ndescription: {desc}\n---\n\n# {name}\n\nWhen to use it: …\n\n"
        "Steps:\n1. …\n", encoding="utf-8")
    return d / SKILL_FILE


def _own_skill(ws: workspaces.Workspace, name: str) -> Path:
    if ws.studio or ws.folder is None:
        raise ValueError("the studio's own workspace has no skills: open a workspace")
    folder = ws.folder / SKILLS_DIR
    f = folder / name / SKILL_FILE
    if not (_NAME.fullmatch(name or "") and f.is_file() and _within(folder, f)):
        raise ValueError(f"no skill {name!r} of this workspace (a root's skills are edited in "
                         "its repository)")
    return f


def own_skill_text(ws: workspaces.Workspace, name: str) -> str:
    """The SKILL.md of one of the workspace's own skills as it is, for the person to edit."""
    return _own_skill(ws, name).read_text(encoding="utf-8", errors="replace")[:MAX_FILE]


def save_skill(ws: workspaces.Workspace, name: str, text: str) -> Path:
    """The person saves the SKILL.md of one of the workspace's own skills (not a root's)."""
    f = _own_skill(ws, name)
    if claude_sessions.mask(text) != text:
        raise ValueError("this text looks like it holds a secret: keep secrets in environment "
                         "variables or the keyring, never in a skill")
    if len(text) > MAX_FILE:
        raise ValueError(f"a SKILL.md has at most {MAX_FILE} characters")
    if not claude_sessions._frontmatter(text).get("description"):
        raise ValueError("keep the front matter with a `description` line: it is what the "
                         "agents see")
    f.write_text(text, encoding="utf-8")
    return f


def skills_folder(ws: workspaces.Workspace) -> Path:
    if ws.studio or ws.folder is None:
        raise ValueError("the studio's own workspace has no skills: open a workspace")
    d = ws.folder / SKILLS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _piece(text: str, offset: int, size: int, **head: Any) -> dict[str, Any]:
    offset = max(0, int(offset or 0))
    part = text[offset:offset + size]
    more = offset + size < len(text)
    return {**head, "text": masked(part), "more": more,
            "next_offset": offset + size if more else None}


# --- the sources of a root's history -----------------------------------------------------------
def learn_dir(ws: workspaces.Workspace) -> Path:
    """Machine-local state of what was learned for a workspace (drafts, learned sources)."""
    return settings.runs_dir / f"@{ws.name}" / ".context"


def learned(ws: workspaces.Workspace, root: str) -> dict[str, dict[str, float]]:
    """{"sessions": {id: last_modified}, "memory": {file: mtime}} already learned for a root."""
    try:
        data = json.loads((learn_dir(ws) / "learned.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sessions": {}, "memory": {}}
    got = data.get(root) if isinstance(data, dict) else None
    got = got if isinstance(got, dict) else {}
    return {"sessions": dict(got.get("sessions") or {}), "memory": dict(got.get("memory") or {})}


def session_ref(session_id: str) -> str:
    """The pointer a lesson keeps to its session: short, enough to find it again."""
    return f"session {session_id[:8]}"


def _match_words(text: str, words: list[str]) -> tuple[str, int]:
    low = [w.lower() for w in words if w.strip()]
    paras = [p for p in text.split("\n\n") if any(w in p.lower() for w in low)]
    out, size = [], 0
    for p in paras:
        p = p if len(p) <= 1_200 else p[:1_200].rsplit(" ", 1)[0] + " …"
        if size + len(p) > EXCERPT:
            break
        out.append(p)
        size += len(p) + 5
    return "\n\n…\n\n".join(out), len(paras)


def read_source(ws: workspaces.Workspace, root: str, ref: str, words: list[str] | None = None,
                offset: int = 0) -> dict[str, Any]:
    """An excerpt of the session (or memory note) a lesson points to: the paragraphs with
    `words`, else a piece from `offset`. Only sources learned for this root on this machine."""
    m = _REF.match(ref or "")
    if not m:
        raise ValueError("give the pointer as the history writes it: `session 1a2b3c4d` or "
                         "`memory <file>`")
    kind, key = m.group(1).lower(), m.group(2)
    if ws.studio or ws.spec is None or root not in ws.spec.roots:
        raise ValueError(f"unknown root {root!r}")
    folder = ws.resolve(None)[1].get(root) or ""
    seen = learned(ws, root)
    if kind == "session":
        ids = [s for s in seen["sessions"] if s.startswith(key)]
        if len(ids) != 1:
            raise ValueError(f"no learned session {key!r} for the root {root!r} on this machine"
                             if not ids else f"{key!r} names more than one session: give more of it")
        text = claude_sessions.digest(ids[0], folder)
        if not text.strip():
            raise ValueError("that session is no longer on this machine")
        name = session_ref(ids[0])
    else:
        if key not in seen["memory"]:
            raise ValueError(f"no learned memory note {key!r} for the root {root!r}")
        text = claude_sessions.memory_digest(folder, [key])
        if not text.strip():
            raise ValueError("that memory note is no longer on this machine")
        name = f"memory {key}"
    if words:
        found, n = _match_words(text, words)
        return {"source": name, "paragraphs": n, "text": masked(found)
                or "nothing found: try other words, or read it without words"}
    return _piece(text, offset, EXCERPT, source=name)
