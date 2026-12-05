"""Skills of this machine and their on/off levels (read-only: a skill is text, nothing is run).

Where skills come from (`available`):
- the workspace's own `skills/` (plain names) and each root's `.claude/skills` (`<root>/<name>`),
  read live by `context_sources`;
- the person's Claude Code skills `~/.claude/skills` (`~/<name>`);
- the Claude Code CLI plugins that are installed and turned on (`plugins/installed_plugins.json` +
  `enabledPlugins` in `settings.json`): `<plugin>:<name>`;
- the plugins of the Claude desktop app (`%LOCALAPPDATA%/Claude-Data/*/rpm/**/plugin_*`, an
  internal folder of the app that may change in an update: Refresh says when it is not found).

The machine ones are kept in a cache (`~/.agent-flow-studio/skills.json`), built on first use and
again with `refresh()`. Every skill is on unless a level turns it off: the studio (only for its
own workspace) or the workspace, then the flow, then the agent (`skills_off` lists).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from . import claude_sessions

SKILL_FILE = "SKILL.md"
MAX_DESCRIPTION = 1_000  # kept (masked) for search; the prompt shows PROMPT_DESCRIPTION
PROMPT_DESCRIPTION = 120
MAX_FILE = 500_000
MAX_PER_SOURCE = 300


def claude_home() -> Path:
    return Path(os.getenv("AFS_CLAUDE_HOME", Path.home() / ".claude"))


def app_data() -> Path:
    """The Claude desktop app's data folder (Windows); undocumented, so it may move."""
    default = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Claude-Data"
    return Path(os.getenv("AFS_CLAUDE_APP_DATA", default))


def cache_file() -> Path:
    return Path(os.getenv("AFS_SKILLS_CACHE", Path.home() / ".agent-flow-studio" / "skills.json"))


def _within(base: Path, path: Path) -> bool:
    try:
        return base.resolve() in path.resolve().parents
    except OSError:
        return False


def _masked(text: str) -> str:
    from .context_sources import masked
    return masked(text)


def read_folder(folder: Path, prefix: str, source: str, only: set[str] | None = None,
                **extra: Any) -> list[dict[str, Any]]:
    """The skills of a folder of skills (`<folder>/<name>/SKILL.md`), never through a link out;
    `only`: just these skill folders."""
    from .context_sources import _NAME
    found: list[dict[str, Any]] = []
    if not folder.is_dir():
        return found
    for d in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        f = d / SKILL_FILE
        if only is not None and d.name not in only:
            continue
        if not (_NAME.fullmatch(d.name) and f.is_file() and _within(folder, f)):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")[:MAX_FILE]
        except OSError:
            continue
        meta = claude_sessions._frontmatter(text)
        desc = " ".join(str(meta.get("description") or "").split())[:MAX_DESCRIPTION]
        found.append({"name": prefix + d.name, "description": _masked(desc), "chars": len(text),
                      "source": source, "folder": str(d), **extra})
        if len(found) >= MAX_PER_SOURCE:
            break
    return found


def _declared(path: Path, plugin: str) -> list[str] | None:
    """The skill folders a plugin declares (`skills` in its plugin.json, or in its entry of the
    marketplace.json next to it, as the CLI reads them); None: every folder of `skills/`."""
    meta = path / ".claude-plugin"
    for f, pick in (("plugin.json", lambda d: d),
                    ("marketplace.json", lambda d: next(
                        (p for p in d.get("plugins") or [] if isinstance(p, dict)
                         and p.get("name") == plugin), None))):
        try:
            entry = pick(json.loads((meta / f).read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(entry, dict) and entry.get("skills") is not None:
            got = entry["skills"]
            return [str(x) for x in (got if isinstance(got, list) else [got])]
    return None


def _plugin_skills(path: Path, plugin: str, source: str) -> list[dict[str, Any]]:
    """A plugin's skills: the declared folders (inside the plugin), else all of `skills/`."""
    declared = _declared(path, plugin)
    if declared is None:
        return read_folder(path / "skills", f"{plugin}:", source, plugin=plugin)
    by_parent: dict[Path, set[str]] = {}
    for rel in declared:
        d = path / rel
        if not _within(path, d):
            continue
        if (d / SKILL_FILE).is_file():  # one skill
            by_parent.setdefault(d.parent, set()).add(d.name)
        elif d.is_dir():  # a folder of skills
            by_parent.setdefault(d, set()).update(x.name for x in d.iterdir())
    out: list[dict[str, Any]] = []
    for parent, names in by_parent.items():
        out += read_folder(parent, f"{plugin}:", source, only=names, plugin=plugin)
    return out


def _cli_plugins() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    home = claude_home()
    src: dict[str, Any] = {"kind": "plugins", "path": str(home / "plugins"), "found": False}
    try:
        enabled = json.loads((home / "settings.json").read_text(encoding="utf-8")) \
            .get("enabledPlugins") or {}
        installed = json.loads((home / "plugins" / "installed_plugins.json")
                               .read_text(encoding="utf-8")).get("plugins") or {}
    except (OSError, ValueError, AttributeError):
        return [], src
    src["found"] = True
    out: list[dict[str, Any]] = []
    for key, on in enabled.items():
        if on is not True or not isinstance(installed.get(key), list):
            continue
        plugin = key.split("@", 1)[0]
        for inst in installed[key][:1]:  # the copy the CLI uses
            path = Path(str(inst.get("installPath") or ""))
            out += _plugin_skills(path, plugin, "plugin")
    return out, src


def _app_plugins() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    root = app_data()
    src: dict[str, Any] = {"kind": "app", "path": str(root), "found": root.is_dir()}
    newest: dict[str, tuple[float, Path]] = {}
    if src["found"]:
        for meta in root.glob("*/rpm/**/plugin_*/.claude-plugin/plugin.json"):
            try:
                name = str(json.loads(meta.read_text(encoding="utf-8")).get("name") or "")
                when = meta.stat().st_mtime
            except (OSError, ValueError, AttributeError):
                continue
            if name and (name not in newest or when > newest[name][0]):
                newest[name] = (when, meta.parent.parent)
        src["found"] = bool(newest)
    out: list[dict[str, Any]] = []
    for name in sorted(newest):
        out += _plugin_skills(newest[name][1], name, "app")
    return out, src


def _build() -> dict[str, Any]:
    personal = claude_home() / "skills"
    skills = read_folder(personal, "~/", "personal")
    sources = [{"kind": "personal", "path": str(personal), "found": personal.is_dir()}]
    for get in (_cli_plugins, _app_plugins):
        got, src = get()
        sources.append(src)
        have = {s["name"] for s in skills}
        skills += [s for s in got if s["name"] not in have]  # a plugin in both: the CLI's copy
    return {"built": time.time(), "skills": skills, "sources": sources}


def _save(data: dict[str, Any]) -> None:
    f = cache_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


_memo: tuple[str, float, dict[str, Any]] | None = None  # (file, mtime, data): read once per change


def machine() -> dict[str, Any]:
    """The cached skills of this machine {built, skills, sources} (built on first use)."""
    global _memo
    f = cache_file()
    try:
        when = f.stat().st_mtime
        if _memo and _memo[0] == str(f) and _memo[1] == when:
            return _memo[2]
        data = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("skills"), list):
            _memo = (str(f), when, data)
            return data
    except (OSError, ValueError):
        pass
    data = _build()
    _save(data)
    return data


def refresh() -> dict[str, Any]:
    """Looks for the machine's skills again: what is new, what is gone, which source is missing."""
    try:
        before = {s["name"] for s in json.loads(cache_file().read_text(encoding="utf-8"))["skills"]}
    except (OSError, ValueError, KeyError, TypeError):
        before = None
    data = _build()
    _save(data)
    now = {s["name"] for s in data["skills"]}
    return {"count": len(now), "added": sorted(now - before) if before is not None else [],
            "removed": sorted(before - now) if before is not None else [],
            "missing_sources": [s for s in data["sources"] if not s["found"]],
            "sources": data["sources"]}


def available(ws: Any, roots: list[str] | None = None) -> list[dict[str, Any]]:
    """Every skill an agent of this workspace could have (before the off lists): the workspace's
    and its roots' (only `roots`, None = all), then the machine's."""
    from . import context_sources
    own = [{**s, "source": "root" if s.get("root") else "workspace"}
           for s in context_sources.list_skills(ws, roots)]
    names = {s["name"] for s in own}
    return own + [s for s in machine()["skills"] if s["name"] not in names]


def off_above(ws: Any, flow: Any = None, agent: Any = None) -> list[list[str]]:
    """The off lists that apply, from the top: the studio's (its own workspace) or the
    workspace's, then the flow's and the agent's when given."""
    from . import studio_settings
    top = studio_settings.load().skills_off if ws.studio or ws.spec is None \
        else list(ws.spec.skills_off)
    levels = [top]
    if flow is not None:
        levels.append(list(flow.skills_off))
    if agent is not None:
        levels.append(list(agent.skills_off))
    return levels


def agent_skills(ws: Any, flow: Any, agent: Any, roots: list[str] | None) -> list[dict[str, Any]]:
    """The skills an agent has: available ones not turned off on any level above or at it."""
    off = {n for level in off_above(ws, flow, agent) for n in level}
    return [s for s in available(ws, roots) if s["name"] not in off]


def index(skills: list[dict[str, Any]]) -> str:
    """The prompt's list: one line per skill, its name and the start of its description."""
    def short(d: str) -> str:
        return d if len(d) <= PROMPT_DESCRIPTION else d[:PROMPT_DESCRIPTION - 1].rstrip() + "…"
    return "\n".join(f"- `{s['name']}`: {short(s['description']) or 'no description'}"
                     for s in skills)


def read(skills: list[dict[str, Any]], name: str, file: str | None = None,
         offset: int = 0) -> dict[str, Any]:
    """A piece of a skill of this list (its SKILL.md or one of its own text files)."""
    from .context_sources import PIECE, _piece
    s = next((x for x in skills if x["name"] == name), None)
    if s is None:
        raise ValueError(f"no skill {name!r} for you; find one with `context.skill_search`")
    d = Path(s["folder"])
    f = d / (file or SKILL_FILE)
    if not (_within(d, f) and f.is_file()):
        files = sorted(str(p.relative_to(d)).replace("\\", "/") for p in d.rglob("*")
                       if p.is_file() and _within(d, p))[:50]
        raise ValueError(f"no file {file!r} in the skill {name!r}; its files: " + ", ".join(files))
    raw = f.read_bytes()[:MAX_FILE]
    if b"\x00" in raw[:4096]:
        raise ValueError(f"{file} is not a text file")
    return _piece(raw.decode("utf-8", errors="replace"), offset, PIECE, skill=name,
                  file=file or SKILL_FILE)


def search(skills: list[dict[str, Any]], query: str, limit: int = 12) -> list[dict[str, Any]]:
    """The skills whose name or description has the most words of the query."""
    words = [w for w in query.lower().split() if len(w) > 1][:12]
    scored = []
    for s in skills:
        hay = (s["name"] + " " + s["description"]).lower()
        score = sum(hay.count(w) + (3 if w in s["name"].lower() else 0) for w in words)
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [{"name": s["name"], "description": s["description"]} for _, s in scored[:limit]]
