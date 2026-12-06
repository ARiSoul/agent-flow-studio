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


_public: dict[Path, bool] = {}  # per SKILL.md: only a .gitignore change alters it


def _is_public(md: Path) -> bool:
    if md not in _public:
        _public[md] = _in_public_repo(md)
    return _public[md]


def _candidates() -> list[tuple[str, Path]]:
    """(root, SKILL.md) of every skill with a flow block; nothing is parsed."""
    out: list[tuple[str, Path]] = []
    for root, base in _roots():
        skills = base / ".claude" / "skills"
        if not skills.is_dir():
            continue
        for md in sorted(skills.glob("*/SKILL.md")):
            try:
                if MARK in md.read_bytes().decode("utf-8"):
                    out.append((root, md))
            except (OSError, ValueError):
                continue
    return out


def _clashes(cands: list[tuple[str, Path]]) -> set[str]:
    counts: dict[str, int] = {}
    for _, md in cands:
        counts[md.parent.name] = counts.get(md.parent.name, 0) + 1
    return {n for n, c in counts.items() if c > 1} | (_studio_names() & set(counts))


def _ref(root: str, md: Path, clashes: set[str]) -> tuple[CCFlowRef, Skill]:
    sk = read_skill(md.read_bytes().decode("utf-8"))
    name = md.parent.name
    error = str(sk.error) if sk.error else None
    if name in clashes:
        error = error or str(_name_taken(name))
    ref = CCFlowRef(name, root, md.parent, sk.flow.title if sk.flow else name,
                    sk.error is None and name not in clashes, error,
                    not root.startswith("ext:") and _is_public(md))
    return ref, sk


def scan() -> list[CCFlowRef]:
    cands = _candidates()
    clashes = _clashes(cands)
    return [_ref(r, md, clashes)[0] for r, md in cands]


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
    cands = _candidates()
    hit = next(((r, md) for r, md in cands if md.parent.name == name), None)
    if hit is None:
        raise LookupError(name)
    clashes = _clashes(cands)
    ref, sk = _ref(hit[0], hit[1], clashes)
    md = hit[1]
    own = dict(_roots())[ref.root]
    root_dirs = [own]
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


def root_dir(ref: CCFlowRef) -> Path:
    """The folder of the flow's root (a workspace root, or the extension's folder)."""
    return dict(_roots())[ref.root]


def used_by(root: str) -> dict[str, list[str]]:
    """Agent name -> the flows of ``root`` whose steps use it (a broken block counts none)."""
    out: dict[str, list[str]] = {}
    for r, md in _candidates():
        if r != root:
            continue
        try:
            flow = read_skill(md.read_bytes().decode("utf-8")).flow
        except (OSError, ValueError):
            continue
        for a in dict.fromkeys(s.agent for s in (flow.steps.values() if flow else []) if s.agent):
            out.setdefault(a, []).append(md.parent.name)
    return out
