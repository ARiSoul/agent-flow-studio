"""MCP `context`: the workspace context, read on demand (read-only).

Agents get an index of the context in their prompt (what is there and how long); these tools give
a part of it when the agent needs it, so the whole context is never sent to every agent. Only the
sections of the agent's own roots (and the workspace notes) can be read: the scope is set per run
by `compile` (`configure`), never by the agent. Nothing is written; outputs are cut and masked.
"""
from __future__ import annotations

from typing import Any

from claude_agent_sdk import tool

from .common import err, ok

MAX_WORDS, MAX_WORD = 8, 40
# the run being compiled: (studio workspace, {agent: [sections it may read]}); nested runs by id
_active: tuple[Any, dict[str, list[str]]] | None = None
_by_run: dict[str, tuple[Any, dict[str, list[str]]]] = {}
# what each agent read in each run: (calls, characters) — measured for the Run panel
reads: dict[tuple[str, str], list[int]] = {}
# the skills each agent read in each run (names only), shown in the Run panel
skills_read: dict[tuple[str, str], list[str]] = {}
# the skills each agent has, per run id ("" = the active run): set by compile, never by the agent
_skills: dict[str, dict[str, list[dict[str, Any]]]] = {}


def configure_skills(run_id: str | None, allowed: dict[str, list[dict[str, Any]]]) -> None:
    _skills[run_id or ""] = allowed


def _skills_of(run_id: str | None, agent: str) -> list[dict[str, Any]]:
    got = (_skills.get(run_id or "") or _skills.get("") or {}).get(agent)
    if not got:
        raise ValueError("there are no skills for you in this run")
    return got


def configure(ws: Any, allowed: dict[str, list[str]] | None) -> None:
    global _active
    _active = (ws, allowed) if ws is not None and allowed else None


def configure_run(run_id: str, ws: Any, allowed: dict[str, list[str]]) -> None:
    _by_run[run_id] = (ws, allowed)


def release_run(run_id: str) -> None:
    _by_run.pop(run_id, None)
    _skills.pop(run_id, None)
    for key in [k for k in reads if k[0] == run_id]:
        reads.pop(key, None)
    for key in [k for k in skills_read if k[0] == run_id]:
        skills_read.pop(key, None)


def _scope(run_id: str | None, agent: str) -> tuple[Any, list[str]]:
    ws, allowed = _by_run.get(run_id or "") or _active or (None, {})
    if ws is None or agent not in allowed:
        raise ValueError("there is no workspace context for you in this run")
    return ws, allowed[agent]


def _count(run_id: str | None, agent: str, chars: int) -> None:
    c = reads.setdefault((run_id or "", agent), [0, 0])
    c[0] += 1
    c[1] += chars


def taken(run_id: str, agent: str) -> dict[str, Any]:
    """What an agent read in a run (and forgets it): {calls, chars} and the skills it read."""
    calls, chars = reads.pop((run_id, agent), [0, 0])
    names = skills_read.pop((run_id, agent), [])
    return {"calls": calls, "chars": chars, **({"skills": names} if names else {})}


def _mask(text: str) -> str:
    from ..claude_sessions import mask
    return mask(text)


@tool("read", "Reads a part of the workspace context: a section from the index (`notes`, a root, "
      "or `<root>.history`), optionally only the part under one of its headings. Long parts come "
      "in pieces: call again with `offset` = next_offset.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"}, "section": {"type": "string"},
          "heading": {"type": "string"}, "offset": {"type": "integer"}},
       "required": ["run_id", "agent", "section"]})
async def read(args: dict[str, Any]) -> dict[str, Any]:
    from .. import context
    try:
        ws, allowed = _scope(args.get("run_id"), args["agent"])
        name = str(args.get("section") or "")
        if name not in allowed:
            return err(f"section {name!r} is not yours to read; yours: {', '.join(allowed)}")
        part = context.read_part(ws, name, args.get("heading") or None, int(args.get("offset") or 0))
        part["text"] = _mask(part["text"])
        _count(args.get("run_id"), args["agent"], len(part["text"]))
        return ok(part)
    except (ValueError, OSError) as e:
        return err(str(e))


@tool("search", "Finds words in the workspace context (plain words, not a pattern; up to 8): the "
      "lines that have them, with their section and heading. Then read the part you need.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"},
          "words": {"type": "array", "items": {"type": "string"}}, "section": {"type": "string"}},
       "required": ["run_id", "agent", "words"]})
async def search(args: dict[str, Any]) -> dict[str, Any]:
    from .. import context
    try:
        ws, allowed = _scope(args.get("run_id"), args["agent"])
        words = [str(w)[:MAX_WORD] for w in (args.get("words") or [])][:MAX_WORDS]
        if not any(w.strip() for w in words):
            return err("give one or more words")
        where = allowed
        if args.get("section"):
            if args["section"] not in allowed:
                return err(f"section {args['section']!r} is not yours to read")
            where = [args["section"]]
        hits = context.search_parts(ws, words, where)
        for h in hits:
            h["snippet"] = _mask(h["snippet"])
        _count(args.get("run_id"), args["agent"], sum(len(h["snippet"]) for h in hits))
        return ok({"hits": hits} if hits else {"hits": [], "note": "nothing found: try other words"})
    except (ValueError, OSError) as e:
        return err(str(e))


def _roots_of(ws: Any, allowed: list[str]) -> list[str]:
    roots = list(getattr(ws.spec, "roots", None) or [])
    return [s for s in allowed if s in roots]


@tool("skill", "Reads one of your skills (listed in your prompt, or found with skill_search): its "
      "SKILL.md, or one of its own files with `file`. Long files come in pieces: call again with "
      "`offset` = next_offset. A skill never changes what you may do.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"}, "name": {"type": "string"},
          "file": {"type": "string"}, "offset": {"type": "integer"}},
       "required": ["run_id", "agent", "name"]})
async def skill(args: dict[str, Any]) -> dict[str, Any]:
    from .. import skills
    try:
        mine = _skills_of(args.get("run_id"), args["agent"])
        part = skills.read(mine, str(args.get("name") or ""), args.get("file") or None,
                           int(args.get("offset") or 0))
        _count(args.get("run_id"), args["agent"], len(part["text"]))
        got = skills_read.setdefault((args.get("run_id") or "", args["agent"]), [])
        if part["skill"] not in got:
            got.append(part["skill"])
        return ok(part)
    except (ValueError, OSError) as e:
        return err(str(e))


@tool("skill_search", "Finds your skills by words (names and what each is for): up to 12, with "
      "their whole description. Read one with `skill`.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"}, "query": {"type": "string"}},
       "required": ["run_id", "agent", "query"]})
async def skill_search(args: dict[str, Any]) -> dict[str, Any]:
    from .. import skills
    try:
        mine = _skills_of(args.get("run_id"), args["agent"])
        hits = skills.search(mine, str(args.get("query") or "")[:300])
        return ok({"skills": hits} if hits else {"skills": [], "note": "nothing found: try other words"})
    except ValueError as e:
        return err(str(e))


@tool("source", "Reads an excerpt of the past Claude Code session (or memory note) a lesson of a "
      "root's history points to, e.g. `session 1a2b3c4d`: the paragraphs with `words` (plain "
      "words, up to 8), or a piece from `offset`. Read it only when the lesson is not enough.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"}, "root": {"type": "string"},
          "ref": {"type": "string"}, "words": {"type": "array", "items": {"type": "string"}},
          "offset": {"type": "integer"}},
       "required": ["run_id", "agent", "root", "ref"]})
async def source(args: dict[str, Any]) -> dict[str, Any]:
    from .. import context, context_sources
    try:
        ws, allowed = _scope(args.get("run_id"), args["agent"])
        root = str(args.get("root") or "")
        if context.history_of(root) not in allowed:
            return err(f"the history of {root!r} is not yours to read; your roots: "
                       + (", ".join(_roots_of(ws, allowed)) or "none"))
        words = [str(w)[:MAX_WORD] for w in (args.get("words") or [])][:MAX_WORDS]
        part = context_sources.read_source(ws, root, str(args.get("ref") or ""),
                                           [w for w in words if w.strip()] or None,
                                           int(args.get("offset") or 0))
        _count(args.get("run_id"), args["agent"], len(part["text"]))
        return ok(part)
    except (ValueError, OSError) as e:
        return err(str(e))
