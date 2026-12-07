"""The view the canvas draws: a Claude Code flow as a FlowSpec-shaped dict, and back.

The skill's block and the agent files stay the only copy. ``to_view`` builds a draft the editor
can draw and edit; what a FlowSpec cannot hold goes in ``side`` and comes back in ``from_view``.
The view keys agents by *step id*; the agent file's name is in ``side["steps"][id]["agent"]``.
"""

from __future__ import annotations

import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..builder.types import IOType
from .agents import DEFAULT_TOOLS, CCAgent
from .block import CCEdge, CCFlow, CCInput, CCStep

NATIVE_TO_TOOL = {
    "Read": "workspace.read", "Glob": "workspace.glob", "Grep": "workspace.grep",
    "Edit": "workspace.edit", "Write": "workspace.write", "Bash": "workspace.bash",
}
_TOOL_TO_NATIVE = {v: k for k, v in NATIVE_TO_TOOL.items()}


# `{name}` alone (not next to another brace) is an input part; every other brace is text.
_PART = re.compile(r"(?<!\{)\{([A-Za-z_]\w*)\}(?!\})")
_BACK = re.compile(r"\{\{|\}\}|\{input\.([A-Za-z_]\w*)\}")
_KIND = {"text": "text", "number": "number", "choice": "choice", "bool": "boolean",
         "path": "text"}


def _io(i: CCInput) -> dict[str, Any]:
    """A block input as a FlowSpec input (text when it does not fit its own type)."""
    raw = {"type": _KIND[i.type], "description": i.description, "required": not i.optional,
           "options": list(i.options) if i.type == "choice" else [], "default": i.default}
    try:
        return IOType(**raw).model_dump(exclude_defaults=True)
    except ValueError:
        return {"type": "text", "description": i.description, "required": not i.optional}


def _show(text: str, inputs: Any) -> str:
    """A block message as the view's template: input parts as {input.x}, other braces escaped."""
    out, pos = [], 0
    for m in _PART.finditer(text):
        if m.group(1) in inputs:
            out.append(text[pos:m.start()].replace("{", "{{").replace("}", "}}"))
            out.append("{input." + m.group(1) + "}")
            pos = m.end()
    out.append(text[pos:].replace("{", "{{").replace("}", "}}"))
    return "".join(out)


def _unshow(text: str) -> str:
    def one(m: re.Match[str]) -> str:
        if m.group(1):
            return "{" + m.group(1) + "}"
        return m.group(0)[0]
    return _BACK.sub(one, text)


def _model(m: str | None) -> str | None:
    return m or None


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:80]
    return ""


def to_view(flow: CCFlow, agents: dict[str, CCAgent], layout: dict, name: str, description: str,
            used_by: dict[str, list[str]] | None = None,
            rules: str = "ok", *, root: Path) -> tuple[dict, dict]:
    used_by = used_by or {}
    spec_agents: dict[str, Any] = {}
    gates: dict[str, Any] = {}
    steps_side: dict[str, Any] = {}
    extra_tools: dict[str, list[str]] = {}
    for sid, st in flow.steps.items():
        side_step: dict[str, Any] = {
            "reads": list(st.reads), "writes": list(st.writes), "shows": list(st.shows),
            "note": st.note, "max_runs": st.max_runs, "join": st.join,
        }
        if st.agent is not None:
            ag = agents.get(st.agent)
            side_step.update(agent=st.agent, message=st.message,
                             user=bool(ag and ag.user),
                             shadows_user=bool(ag and ag.shadows_user),
                             used_by=list(used_by.get(st.agent, [])))
            tools: list[str] = []
            if ag is not None:
                for t in ag.tools:
                    if t in NATIVE_TO_TOOL:
                        tools.append(NATIVE_TO_TOOL[t])
                    elif t not in extra_tools.setdefault(st.agent, []):
                        extra_tools[st.agent].append(t)
            extra_tools.setdefault(st.agent, [])
            spec_agents[sid] = {
                "description": (ag.description if ag and ag.description else st.agent),
                "prompt": ag.body if ag else "",
                "tools": tools, "model": _model(ag.model) if ag else None,
                "max_runs": st.max_runs, "join": st.join,
            }
        else:
            side_step["message"] = st.message
            shown = _show(st.message, flow.inputs)
            gates[sid] = {"kind": st.gate, "label": _first_line(st.note) or sid,
                          "message": shown if st.gate == "stop" else ""}
        steps_side[sid] = side_step
    spec_layout = {k: v for k, v in layout.items() if k in flow.steps and isinstance(v, dict)}
    first_agent = next((s for s, st in flow.steps.items() if st.agent), None)
    start = next(iter(flow.steps), None)
    if start not in spec_agents:
        start = first_agent
    spec = {
        "version": 1, "name": name, "title": flow.title, "description": description,
        "execution": "graph", "inputs": {k: _io(v) for k, v in flow.inputs.items()},
        "start": start or "", "agents": spec_agents, "gates": gates,
        "task": "Run the flow.", "workspace": {"path": str(Path(root).resolve())}, "layout": spec_layout,
        "edges": [{"from": e.from_, "to": e.to, "when": e.when, "label": e.label or e.on or ""}
                  for e in flow.edges],
    }
    side = {
        "steps": steps_side,
        "order": list(flow.steps),
        "edges": [{"from": e.from_, "to": e.to, "on": e.on, "label": e.label} for e in flow.edges],
        "inputs": {k: v.model_dump() for k, v in flow.inputs.items()},
        "agents_extra_tools": extra_tools,
        "layout_extra": {k: v for k, v in layout.items() if k not in spec_layout},
        "rules": rules,
    }
    return spec, side


def _rebuild_tools(view_tools: list[str], extras: list[str], order: list[str]) -> list[str]:
    new = [_TOOL_TO_NATIVE.get(t, t) for t in view_tools] + list(extras)
    new = list(dict.fromkeys(new))
    kept = [t for t in order if t in new]
    return kept + [t for t in new if t not in kept]


def _match_edges(spec_edges: list[dict], side_edges: list[dict]) -> list[dict]:
    """The side entry of each view edge: same (from, to), in order; the same index first."""
    pools: dict[tuple[Any, Any], list[tuple[int, dict]]] = {}
    for i, se in enumerate(side_edges):
        pools.setdefault((se.get("from"), se.get("to")), []).append((i, se))
    out: list[dict] = []
    for i, e in enumerate(spec_edges):
        pool = pools.get((e["from"], e["to"]), [])
        pick = next((p for p in pool if p[0] == i), pool[0] if pool else None)
        if pick is None:
            out.append({})
        else:
            pool.remove(pick)
            out.append(pick[1])
    return out


_NEW_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_DEVICES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}


def _new_path(sid: str, name: Any, agents: dict[str, CCAgent], root: Path) -> Path:
    if not isinstance(name, str) or not _NEW_NAME.fullmatch(name) or name in _DEVICES:
        raise ValueError(f"step {sid!r}: {name!r} is not a valid agent name")
    path = Path(root) / ".claude" / "agents" / f"{name}.md"
    key = os.path.normcase(str(path))
    if path.exists() or any(os.path.normcase(str(a.path)) == key for a in agents.values()):
        raise ValueError(f"step {sid!r}: the agent file for {name!r} already exists "
                         "but is not an agent of that name")
    return path


def from_view(spec: dict, side: dict, agents: dict[str, CCAgent],
              *, root: Path) -> tuple[CCFlow, dict[str, CCAgent], dict]:
    """``agents`` is the server's own list: path, user and the file's fields come from it,
    never from ``side`` (which the browser sends back). A name not in it is a new project
    agent, written at ``<root>/.claude/agents/<name>.md``."""
    created: set[str] = set()
    new_paths: dict[str, Path] = {}
    sagents: dict[str, Any] = spec.get("agents", {})
    sgates: dict[str, Any] = spec.get("gates", {})
    sides: dict[str, Any] = side.get("steps", {})
    ids = [i for i in side.get("order", []) if i in sagents or i in sgates]
    ids += [i for i in list(sagents) + list(sgates) if i not in ids]
    steps: dict[str, CCStep] = {}
    edited: dict[str, tuple[str, dict[str, Any]]] = {}  # file name -> (first step, changed fields)
    inputs = {k: CCInput(**v) for k, v in side.get("inputs", {}).items()}
    for sid in ids:
        ss = sides.get(sid, {})
        common = {
            "reads": ss.get("reads", []), "writes": ss.get("writes", []),
            "shows": ss.get("shows", []), "note": ss.get("note", ""),
        }
        if sid in sagents:
            a = sagents[sid]
            fname = ss.get("agent", sid)
            if not isinstance(fname, str):
                raise ValueError(f"step {sid!r}: {fname!r} is not a valid agent name")
            base = agents.get(fname)
            if base is None:
                path = _new_path(sid, fname, agents, root)
                base = CCAgent(fname, "", [], None, "", path, False)
                created.add(fname)
                new_paths[fname] = path
            steps[sid] = CCStep(agent=fname, message=ss.get("message", ""),
                                max_runs=a.get("max_runs", 3), join=a.get("join", "all"),
                                **common)
            if base.user:
                continue  # a user agent is read-only: its edits are dropped
            # the tools a view cannot name (WebFetch, mcp__…): the editor's list when it sent
            # one for this agent, else the file's own
            sent = side.get("agents_extra_tools", {}).get(fname)
            if isinstance(sent, list) and all(isinstance(t, str) for t in sent):
                extras = [t for t in sent if t not in NATIVE_TO_TOOL]
            else:
                extras = [t for t in base.tools if t not in NATIVE_TO_TOOL]
            desc = a.get("description", "")
            if desc == (base.description or fname):
                desc = base.description  # shown as the file name only because it was empty
            fields = {
                "description": desc,
                "model": _model(a.get("model")),
                "tools": _rebuild_tools(a.get("tools", []), extras, base.tools),
                "body": a.get("prompt") or "",
            }
            if fname in created and not fields["tools"]:
                fields["tools"] = list(DEFAULT_TOOLS)
            if not fields["tools"] and base.tools:
                raise ValueError(f"agent {fname!r} needs at least one tool")
            orig = {"description": base.description, "model": _model(base.model),
                    "tools": base.tools, "body": base.body}
            changed = {k: v for k, v in fields.items() if v != orig[k]}
            if fname in edited:
                other_id, merged = edited[fname]
                for k, v in changed.items():
                    if k in merged and merged[k] != v:
                        raise ValueError(
                            f"agent {fname!r} is used by steps {other_id!r} and {sid!r} "
                            f"with different {k}; edit them to match")
                merged.update(changed)
            else:
                edited[fname] = (sid, dict(changed))
        else:
            g = sgates[sid]
            if g.get("kind") not in ("human", "stop"):
                raise ValueError(f"gate {sid!r}: only human and stop gates exist here")
            kept = ss.get("message", "")
            if g["kind"] == "stop" and g.get("message", "") != _show(kept, inputs):
                text = _unshow(g.get("message", ""))
            else:
                text = kept
            steps[sid] = CCStep(gate=g["kind"], message=text,
                                max_runs=ss.get("max_runs", 3), join=ss.get("join", "all"),
                                **common)
    out_agents: dict[str, CCAgent] = {}
    for fname, (_, changed) in edited.items():
        cur = agents.get(fname) or CCAgent(fname, "", [], None, "", new_paths[fname], False)
        out_agents[fname] = replace(cur, **changed) if changed else cur
    edges: list[CCEdge] = []
    spec_edges = spec.get("edges", [])
    for e, se in zip(spec_edges, _match_edges(spec_edges, side.get("edges", [])), strict=True):
        on = se.get("on")
        orig = se.get("label", "")
        label = e.get("label", "")
        if label == (orig or on or ""):
            label = orig
        edges.append(CCEdge(**{"from": e["from"], "to": e["to"], "on": on,
                               "when": e.get("when", ""), "label": label}))
    flow = CCFlow(title=spec.get("title", ""), inputs=inputs, steps=steps, edges=edges)
    layout = {**side.get("layout_extra", {}), **spec.get("layout", {})}
    return flow, out_agents, layout


__all__ = ["NATIVE_TO_TOOL", "from_view", "to_view"]
