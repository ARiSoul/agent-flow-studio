"""Finding and loading Claude Code flows (skills with a ``yaml flow`` block) in the workspace."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from .. import workspaces
from ..extensions import LOADED, extension_root
from ..messages import msg
from .agents import CCAgent, list_agents
from .block import CCFlow, Skill, read_skill
from .check import check

MARK = "```yaml flow"
LAYOUT = "studio.json"

# SKILL.md path -> the last (flow, agents) that read without a block error.
last_good: dict[Path, tuple[CCFlow, dict[str, CCAgent]]] = {}


@dataclass
class CCFlowRef:
    name: str
    root: str  # a workspace root's name, or "ext:<extension>"
    skill_dir: Path
    title: str
    valid: bool
    error: str | None
    public: bool


@dataclass
class LoadedFlow:
    ref: CCFlowRef
    skill: Skill
    agents: dict[str, CCAgent]
    layout: dict[str, Any]
    problems: list[dict[str, Any]]
    stamp: str
    read_only: bool


def _roots() -> list[tuple[str, Path]]:
    out = list(workspaces.current().root_paths().items())
    out += [(f"ext:{n}", extension_root(n)) for n in LOADED.names]
    return out


def _in_public_repo(path: Path) -> bool:
    from ..editor.api.common import _in_public_repo as f
    return f(path)


def _studio_names() -> set[str]:
    """Names of studio flows that still own their name (a flow with ``moved_to`` does not)."""
    from ..builder.compile import flow_locations
    names: set[str] = set()
    try:
        places = flow_locations()
    except Exception:  # noqa: BLE001 — no flows folder is not a problem here
        return names
    for _, d in places:
        for f in d.glob("*/flow.yaml"):
            try:
                raw = yaml.safe_load(f.read_text(encoding="utf-8"))
            except (OSError, ValueError, yaml.YAMLError):
                raw = None
            if not (isinstance(raw, dict) and "moved_to" in raw):
                names.add(f.parent.name)
    return names


def _name_taken(name: str):  # type: ignore[no-untyped-def]
    return msg("cc.name_taken", "another flow is already named {name}", name=name)


def _scan() -> tuple[list[CCFlowRef], set[str]]:
    found: list[CCFlowRef] = []
    for root, base in _roots():
        skills = base / ".claude" / "skills"
        if not skills.is_dir():
            continue
        for md in sorted(skills.glob("*/SKILL.md")):
            try:
                text = md.read_bytes().decode("utf-8")
            except (OSError, ValueError):
                continue
            if MARK not in text:
                continue
            sk = read_skill(text)
            name = md.parent.name
            title = sk.flow.title if sk.flow else name
            found.append(CCFlowRef(
                name, root, md.parent, title, sk.error is None,
                str(sk.error) if sk.error else None,
                not root.startswith("ext:") and _in_public_repo(md)))
    counts: dict[str, int] = {}
    for r in found:
        counts[r.name] = counts.get(r.name, 0) + 1
    studio = _studio_names()
    clashes = {n for n, c in counts.items() if c > 1} | (studio & set(counts))
    for r in found:
        if r.name in clashes:
            r.error = r.error or str(_name_taken(r.name))
    return found, clashes


def scan() -> list[CCFlowRef]:
    return _scan()[0]


def _stamp(ref: CCFlowRef, agents: dict[str, CCAgent], flow: CCFlow | None) -> str:
    h = hashlib.sha256()
    files = [ref.skill_dir / "SKILL.md", ref.skill_dir / LAYOUT]
    if flow:
        for aname in sorted({s.agent for s in flow.steps.values() if s.agent}):
            if aname in agents:
                files.append(agents[aname].path)
    for f in files:
        try:
            h.update(f.read_bytes())
        except OSError:
            h.update(b"-")
        h.update(b"\0")
    return h.hexdigest()


def _layout(ref: CCFlowRef) -> dict[str, Any]:
    try:
        data = json.loads((ref.skill_dir / LAYOUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load(name: str) -> LoadedFlow:
    refs, clashes = _scan()
    ref = next((r for r in refs if r.name == name), None)
    if ref is None:
        raise LookupError(name)
    md = ref.skill_dir / "SKILL.md"
    sk = read_skill(md.read_bytes().decode("utf-8"))
    root_dirs = [p for _, p in _roots()]
    problems: list[dict[str, Any]] = []
    if sk.flow is not None:
        agents = list_agents(root_dirs)
        last_good[md] = (sk.flow, agents)
        flow = sk.flow
        problems = check(flow, agents, roots=root_dirs)
        read_only = False
    else:
        flow, agents = last_good.get(md) or (CCFlow(title=ref.title, steps={}), {})
        sk = replace(sk, flow=flow)
        m = sk.error
        problems = [{"code": m.code, "msg": str(m), "params": m.to_json()["params"],
                     "nodes": []}]
        read_only = True
    if name in clashes:
        m = _name_taken(name)
        problems.append({"code": m.code, "msg": str(m), "params": m.to_json()["params"],
                         "nodes": []})
    return LoadedFlow(ref, sk, agents, _layout(ref), problems, _stamp(ref, agents, flow),
                      read_only)
