"""Claude Code agent files: ``.claude/agents/<name>.md``, read and written without losing bytes."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from ..skills import claude_home
from . import doc as _doc

CC_TOOLS: tuple[str, ...] = (
    "Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebFetch", "WebSearch",
)
CC_MODELS: tuple[str, ...] = ("sonnet", "opus", "haiku", "fable", "inherit")
DEFAULT_TOOLS = ["Read", "Glob", "Grep", "Write"]


@dataclass
class CCAgent:
    name: str
    description: str
    tools: list[str]  # [] = the key is missing: the agent gets every tool
    model: str | None
    body: str
    path: Path
    user: bool
    shadows_user: bool = False


def user_agents_dir() -> Path:
    return claude_home() / "agents"


def _tools(value: object) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else str(value).split(",")
    return [t for t in (str(i).strip() for i in items) if t]


def read_agent(path: Path, user: bool = False) -> CCAgent:
    path = Path(path)
    d = _doc.parse(path.read_bytes().decode("utf-8"))
    name = _doc.get(d, "name")
    desc = _doc.get(d, "description")
    model = _doc.get(d, "model")
    return CCAgent(
        name=str(name) if name else path.stem,
        description=str(desc) if isinstance(desc, str) else "",
        tools=_tools(_doc.get(d, "tools")),
        model=str(model) if isinstance(model, str) and model else None,
        body=d.body,
        path=path,
        user=user,
    )


def _read_dir(folder: Path, user: bool) -> dict[str, CCAgent]:
    found: dict[str, CCAgent] = {}
    if not folder.is_dir():
        return found
    for p in sorted(folder.glob("*.md")):
        try:
            a = read_agent(p, user)
        except (OSError, ValueError, yaml.YAMLError):
            continue
        found.setdefault(a.name, a)
    return found


def _same_dir(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def list_agents(roots: list[Path]) -> dict[str, CCAgent]:
    users = _read_dir(user_agents_dir(), True)
    found: dict[str, CCAgent] = {}
    for root in roots:
        folder = Path(root) / ".claude" / "agents"
        if _same_dir(folder, user_agents_dir()):
            continue  # a root that is the home folder: those agents stay user agents (read-only)
        for name, a in _read_dir(folder, False).items():
            if name not in found:
                found[name] = replace(a, shadows_user=name in users)
    for name, a in users.items():
        found.setdefault(name, a)
    return found


def agent_text(a: CCAgent) -> str:
    """The agent file's new text: only the changed frontmatter keys and the body differ."""
    path = Path(a.path)
    new = False
    try:
        d = _doc.parse(path.read_bytes().decode("utf-8"))
    except FileNotFoundError:
        d, new = _doc.parse(""), True
    cur_name = _doc.get(d, "name")
    if new or (str(cur_name) if cur_name else path.stem) != a.name:  # a new file names itself
        d = _doc.put(d, "name", a.name)
    cur_desc = _doc.get(d, "description")
    if (cur_desc if isinstance(cur_desc, str) else "") != a.description:
        d = _doc.put(d, "description", a.description)
    if a.tools and _tools(_doc.get(d, "tools")) != a.tools:
        d = _doc.put(d, "tools", ", ".join(a.tools))
    if a.model is not None and _doc.get(d, "model") != a.model:
        d = _doc.put(d, "model", a.model)
    return _doc.render(replace(d, body=a.body))


def write_agent(a: CCAgent) -> None:
    if a.user:
        raise ValueError("user agents are read-only")
    _doc.atomic_write(Path(a.path), agent_text(a))
