"""Move to Claude Code: a studio flow (``flow.yaml`` + prompts) becomes Claude Code files once.

``plan`` builds the agent files, the skill's flow block and the list of what does not travel,
and writes nothing. ``apply`` writes the files (none may exist) and marks the old ``flow.yaml``
with ``moved_to`` (that key only; every other byte of the file stays).
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from ..builder.spec import AgentSpec, FlowSpec, RetrySpec
from ..builder.types import IOType
from ..messages import Msg, msg
from . import doc as _doc
from .agents import CC_MODELS, CCAgent, agent_text
from .block import _FILE, CCEdge, CCFlow, CCInput, CCStep, read_skill, write_skill
from .check import _known_models, _model_ok
from .rules import put_rules
from .scan import LAYOUT
from .view import _DEVICES, _NEW_NAME

_NATIVE = {"workspace.read": "Read", "workspace.glob": "Glob", "workspace.grep": "Grep",
           "workspace.edit": "Edit", "workspace.write": "Write", "workspace.bash": "Bash",
           "workspace.git": "Bash"}
_FILES_SERVERS = ("io", "artifacts")  # their work becomes files of the work folder
_GATE_IF = re.compile(r"""^\s*([a-z][a-z0-9_]*)\.decision\s*(==|!=)\s*(["'])(\w+)\3\s*$""")
_OPS = re.compile(r"""("[^"]*"|'[^']*')|(==|!=|>=|<=|>|<)""")
_OP_WORDS = {"==": "is", "!=": "is not", ">=": "is at least", "<=": "is at most",
             ">": "is more than", "<": "is less than"}
_KIND = {"number": "number", "integer": "number", "choice": "choice", "boolean": "bool",
         "path": "path", "file": "path"}
DONE_MESSAGE = "The flow is finished."


@dataclass
class MovePlan:
    files: list[dict[str, Any]]  # {path, kind: agent|skill|studio, exists}
    flow: CCFlow
    agents: list[CCAgent]
    lost: list[dict[str, Any]]  # {code, msg, params, nodes}
    when_from_if: list[dict[str, str]]  # {edge, if, when}
    name: str = ""
    description: str = ""
    root: str = ""
    layout: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Edge:
    from_: str
    to: str
    on: str | None = None
    when: str = ""
    label: str = ""
    ifs: list[str] = field(default_factory=list)


def _item(m: Msg, nodes: list[str]) -> dict[str, Any]:
    return {"code": m.code, "msg": str(m), "params": m.to_json()["params"], "nodes": nodes}


def words(expr: str) -> str:
    """An `if` expression said in words: the comparison signs become words, strings stay."""
    def one(m: re.Match[str]) -> str:
        return m.group(1) if m.group(1) else f" {_OP_WORDS[m.group(2)]} "
    return re.sub(r"\s+", " ", _OPS.sub(one, expr)).strip()


def agent_name(flow: str, agent: str) -> str:
    return f"{flow}-{agent}".replace("_", "-")


def _name_ok(name: str) -> bool:
    return bool(_NEW_NAME.fullmatch(name)) and name not in _DEVICES


def _out_file(name: str, t: IOType, clash: bool, agent: str) -> str:
    ext = ".json" if t.type == "json" or t.multiple else ".md"
    return f"{agent}-{name}{ext}" if clash else f"{name}{ext}"


def _type_words(t: IOType) -> str:
    return t.type + (", list" if t.multiple else "")


def _exists(path: Path) -> bool:
    """The file, or one whose name differs only in case (Windows sees them as one file)."""
    if path.exists():
        return True
    try:
        return any(c.name.lower() == path.name.lower() for c in path.parent.iterdir())
    except OSError:
        return False


def _scheduled(name: str) -> bool:
    from .. import schedules, workspaces
    try:
        return any(s.flow == name for s in schedules.load_all(workspaces.current().name).values())
    except (OSError, ValueError, yaml.YAMLError):
        return False


def _bridged(spec: FlowSpec) -> list[str]:
    """Nodes that are not steps in Claude Code: decision gates, action and subflow nodes."""
    return [g for g, gs in spec.gates.items() if gs.kind == "decision"] + [
        a for a, s in spec.agents.items() if s.action is not None or s.subflow is not None]


def _lost(spec: FlowSpec) -> list[dict[str, Any]]:
    ags = spec.agents.items()
    mcps = set(spec.mcp_servers)
    out: list[dict[str, Any]] = []

    def add(nodes: list[str], m: Msg, cond: bool = False) -> None:
        if nodes or cond:
            out.append(_item(m, nodes))

    add([a for a, s in ags if s.connections or s.write_connections
         or any(t.startswith("connections.") for t in s.tools)],
        msg("cc.move_connector", "connectors do not move: the agents that use them lose them"))
    add([a for a, s in ags if s.action is not None],
        msg("cc.move_action",
            "action nodes do not move: they are left out and their links join around them"))
    add([a for a, s in ags if s.subflow is not None],
        msg("cc.move_subflow",
            "subflow nodes do not move: they are left out and their links join around them"))
    add([a for a, s in ags if any(t.split(".")[0] in mcps for t in s.tools)],
        msg("cc.move_mcp", "external MCP servers do not move: the agents lose their tools"),
        bool(mcps))
    add([a for a, s in ags if s.autonomy == "auto"],
        msg("cc.move_auto", "auto autonomy does not move: Claude Code asks by its own permissions"),
        spec.autonomy == "auto")
    add([], msg("cc.move_show_if",
                "inputs shown only when (show_if) are always asked in Claude Code"),
        any(i.show_if for i in spec.inputs.values()))
    add([], msg("cc.move_retry", "the retry of temporary errors does not move"),
        spec.retry != RetrySpec())
    add([a for a, s in ags if s.context is not None or s.context_roots is not None],
        msg("cc.move_context", "the workspace context settings do not move"),
        spec.context != "index" or spec.context_update != "suggest")
    add([], msg("cc.move_schedule", "the schedules of this flow do not move: they stop"),
        _scheduled(spec.name))
    add([], msg("cc.move_orchestrator",
                "an orchestrator flow moves by the order of its links: the orchestrator's prompt "
                "stays behind"),
        spec.execution == "orchestrator")
    add([a for a, s in ags if any(
            t not in _NATIVE and t.split(".")[0] not in (*_FILES_SERVERS, "connections", *mcps)
            for t in s.tools)],
        msg("cc.move_tool", "these agents lose studio tools that Claude Code does not have"))
    return out


def _tools(a: AgentSpec, reads: list[str], writes: list[str]) -> list[str]:
    tools = list(dict.fromkeys(_NATIVE[t] for t in a.tools if t in _NATIVE))
    if reads and "Read" not in tools:
        tools.insert(0, "Read")
    if writes and "Write" not in tools:
        tools.append("Write")
    return tools or ["Read"]


def _files(spec: FlowSpec) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, str]]:
    """reads, writes and the step note of each agent (by its inputs/outputs and old artifacts)."""
    count: dict[str, int] = {}
    for s in spec.agents.values():
        for o in s.outputs:
            count[o] = count.get(o, 0) + 1
    out_file = {(an, o): _out_file(o, t, count[o] > 1, an)
                for an, s in spec.agents.items() for o, t in s.outputs.items()}
    reads: dict[str, list[str]] = {}
    writes: dict[str, list[str]] = {}
    notes: dict[str, str] = {}
    for an, s in spec.agents.items():
        r: list[str] = []
        lines_in: list[str] = []
        for i, ai in s.inputs.items():
            src = ai.from_ or ""
            parts = src.split(".")
            if parts[0] == "input":
                f = "inputs.md"
            elif parts[0] == "previous" and (parts[1], parts[2]) in out_file:
                f = out_file[(parts[1], parts[2])]
            elif len(parts) == 2 and (parts[0], parts[1]) in out_file:
                f = out_file[(parts[0], parts[1])]
            else:
                f = f"{i}.md"
            r.append(f)
            kind = ai.type or (spec.inputs[parts[1]].type if parts[0] == "input"
                               and len(parts) == 2 and parts[1] in spec.inputs else "text")
            where = f" from {src}" if src else ""
            prev = " (the previous run's)" if parts[0] == "previous" else ""
            lines_in.append(f"{i} ({kind}){where} → {f}{prev}")
        r += list(s.reads)
        w = [out_file[(an, o)] for o in s.outputs] + [x.name for x in s.writes]
        lines_out = [f"{out_file[(an, o)]} ({_type_words(t)})" for o, t in s.outputs.items()]
        reads[an] = [x for x in dict.fromkeys(r) if _FILE.match(x)]
        writes[an] = [x for x in dict.fromkeys(w) if _FILE.match(x)]
        note = []
        if lines_in:
            note.append("Inputs: " + "; ".join(lines_in) + ".")
        if lines_out:
            note.append("Writes: " + "; ".join(lines_out) + ".")
        notes[an] = "\n".join(note)
    return reads, writes, notes


def _edges(spec: FlowSpec, bridged: list[str]) -> list[_Edge]:
    out: list[_Edge] = []
    for e in spec.edges:
        x = _Edge(e.from_, e.to, label=e.label, when=e.when)
        g = spec.gates.get(e.from_)
        human = g is not None and g.kind == "human"
        m = _GATE_IF.match(e.if_) if e.if_ else None
        if human and m and m.group(1) == e.from_ and (
                m.group(2) == "==" and m.group(4) in ("approve", "answer", "reject")
                or m.group(2) == "!=" and m.group(4) == "approve"):
            x.on = "approve" if m.group(2) == "==" and m.group(4) == "approve" else "reply"
        elif e.if_:
            x.when = e.when or words(e.if_)
            x.ifs = [e.if_]
        elif human:
            x.on = "approve"
        elif e.from_ in bridged and not e.when and spec.gates.get(e.from_):
            x.when = "otherwise"  # the decision gate's link without `if`
        out.append(x)
    for n in bridged:  # each left-out node: its incoming links go on to its outgoing ones
        outs = [e for e in out if e.from_ == n and e.to != n]
        new: list[_Edge] = []
        for e in out:
            if e.from_ == n:
                continue
            if e.to == n:
                new += [_Edge(e.from_, o.to, e.on, " and ".join(w for w in (e.when, o.when) if w),
                              e.label or o.label, e.ifs + o.ifs) for o in outs]
            else:
                new.append(e)
        out = new
    return out


def _order(spec: FlowSpec, ids: list[str], edges: list[_Edge]) -> list[str]:
    """The start first, then the steps as the links reach them, then any others."""
    seen = [spec.start] if spec.start in ids else []
    todo = deque(seen)
    while todo:
        cur = todo.popleft()
        for e in edges:
            if e.from_ == cur and e.to in ids and e.to not in seen:
                seen.append(e.to)
                todo.append(e.to)
    return seen + [i for i in ids if i not in seen]


def _inputs(spec: FlowSpec) -> dict[str, CCInput]:
    if not spec.inputs:  # a legacy flow: its one input is also the run id
        return {"input": CCInput(type="text", key=True, description=spec.input.label)}
    out: dict[str, CCInput] = {}
    for k, t in spec.inputs.items():
        kind = "text" if t.multiple else _KIND.get(t.type, "text")
        default = t.default if isinstance(t.default, str | int | float | bool) else None
        out[k] = CCInput(type=kind, optional=not t.required, default=default,  # type: ignore[arg-type]
                         options=list(t.options) if kind == "choice" else [],
                         description=t.description or t.label)
    return out


def plan(spec: FlowSpec, prompts: dict[str, str], root: str) -> MovePlan:
    """What moving the flow into the workspace root ``root`` writes (nothing is written).
    Raises KeyError when ``root`` is not a root of the current workspace."""
    from .. import workspaces
    from ..builder.compile import model_ref

    base = workspaces.current().root_paths()[root]
    lost = _lost(spec)
    bridged = _bridged(spec)
    reads, writes, notes = _files(spec)
    known = _known_models()
    cli_known = len(known) > len(CC_MODELS)
    agents: dict[str, CCAgent] = {}
    steps: dict[str, CCStep] = {}
    bad_model: list[str] = []
    names: dict[str, list[str]] = {}
    for an, a in spec.agents.items():
        if an in bridged:
            continue
        name = agent_name(spec.name, an)
        names.setdefault(name, []).append(an)
        model, _ = model_ref(spec, a)
        if model and not _model_ok(model, known, cli_known):
            bad_model.append(an)
            model = None
        body = a.prompt if a.prompt is not None else prompts.get(a.prompt_file or "", "")
        agents[an] = CCAgent(name, a.description, _tools(a, reads[an], writes[an]), model, body,
                             base / ".claude" / "agents" / f"{name}.md", False)
        steps[an] = CCStep(agent=name, reads=reads[an], writes=writes[an], note=notes[an],
                           max_runs=a.max_runs, join=a.join)
    if bad_model:
        lost.append(_item(msg("cc.move_model",
                              "these agents use a model Claude Code does not know; they get the "
                              "session's model"), bad_model))
    bad = [n for n, ans in names.items() if len(ans) > 1 or not _name_ok(n)]
    if bad:
        lost.append(_item(msg("cc.move_name", "these agent names cannot be Claude Code agent "
                              "names: {names}", names=", ".join(bad)),
                          [a for n in bad for a in names[n]]))
    edges = _edges(spec, bridged)
    for gid, g in spec.gates.items():
        if gid in bridged:
            continue
        shows: list[str] = []
        if g.kind == "human":
            for e in edges:
                if e.to == gid and e.from_ in steps and steps[e.from_].agent:
                    shows += steps[e.from_].writes
        steps[gid] = CCStep(gate=g.kind, message=g.message, note=g.label,
                            shows=list(dict.fromkeys(shows)))
    ends = [g for g, s in steps.items() if s.gate == "human"
            and not any(e.from_ == g and e.on == "approve" for e in edges)]
    if ends:  # an approval with nowhere to go ends the flow (as in the studio)
        done = next(n for n in ("done", *(f"done_{i}" for i in range(2, 99))) if n not in steps)
        steps[done] = CCStep(gate="stop", message=DONE_MESSAGE)
        edges += [_Edge(g, done, "approve") for g in ends]
    order = _order(spec, list(steps), edges)
    flow = CCFlow(title=spec.title, inputs=_inputs(spec), steps={s: steps[s] for s in order},
                  edges=[CCEdge(**{"from": e.from_, "to": e.to, "on": e.on, "when": e.when,
                                   "label": e.label}) for e in edges])
    when_from_if = [{"edge": f"{e.from_}→{e.to}", "if": " and ".join(e.ifs), "when": e.when}
                    for e in edges if e.ifs]
    skill = base / ".claude" / "skills" / spec.name
    files = [{"path": str(a.path), "kind": "agent", "exists": _exists(a.path)}
             for a in agents.values()]
    files += [{"path": str(skill / "SKILL.md"), "kind": "skill",
               "exists": _exists(skill / "SKILL.md")},
              {"path": str(skill / LAYOUT), "kind": "studio", "exists": _exists(skill / LAYOUT)}]
    layout = {k: v.model_dump(exclude_none=True) for k, v in spec.layout.items() if k in steps}
    return MovePlan(files, flow, [agents[s] for s in order if s in agents], lost, when_from_if,
                    spec.name, spec.description or spec.title, root, layout)


def skill_text(p: MovePlan) -> str:
    d = _doc.put(_doc.put(_doc.parse(""), "name", p.name), "description", p.description)
    start = _doc.render(replace(d, body=put_rules("")))
    return write_skill(read_skill(start), p.flow, p.name, p.description)


def texts(p: MovePlan) -> list[tuple[Path, str]]:
    """Every file the move writes, with its text (the agents, SKILL.md, studio.json)."""
    import json
    out = [(Path(a.path), agent_text(a)) for a in p.agents]
    skill = Path(p.files[-1]["path"]).parent
    out.append((skill / "SKILL.md", skill_text(p)))
    out.append((skill / LAYOUT, json.dumps(p.layout, indent=2, ensure_ascii=False) + "\n"))
    return out


class MoveRefused(ValueError):
    def __init__(self, item: dict[str, Any], paths: list[str] | None = None):
        super().__init__(item["msg"])
        self.item = item
        self.paths = paths or []


def moved_to(p: MovePlan) -> str:
    return f"{p.root}/.claude/skills/{p.name}"


def mark_moved(text: str, value: str) -> str:
    """The flow.yaml text with `moved_to` set; every other line stays as it is."""
    eol = "\r\n" if "\r\n" in text else "\n"
    line = yaml.safe_dump({"moved_to": value}, allow_unicode=True, width=10_000).rstrip("\n")
    found = re.search(r"^moved_to:[^\r\n]*", text, re.MULTILINE)
    if found:
        return text[:found.start()] + line + text[found.end():]
    if text and not text.endswith("\n"):
        text += eol
    return text + line + eol


def apply(p: MovePlan, flow_dir: Path, *, public: bool = False) -> None:
    """Writes the plan's files and marks ``flow_dir/flow.yaml``. Refuses (MoveRefused, nothing
    written) a plan with names that cannot be agent names or any file that exists; with
    ``public`` every text is checked for private terms first (PrivateTermsError)."""
    if any(x["code"] == "cc.move_name" for x in p.lost):
        raise MoveRefused(next(x for x in p.lost if x["code"] == "cc.move_name"))
    out = texts(p)
    taken = [str(path) for path, _ in out if _exists(path)]
    if taken:
        raise MoveRefused(_item(msg("cc.move_exists", "these files exist already: {paths}",
                                    paths=", ".join(taken)), []), taken)
    if public:
        from ..publish import check_public
        for _, text in out:
            check_public(text)
    flow_yaml = Path(flow_dir) / "flow.yaml"
    old = flow_yaml.read_bytes().decode("utf-8")
    for path, text in out:
        _doc.atomic_write(path, text)
    _doc.atomic_write(flow_yaml, mark_moved(old, moved_to(p)))


__all__ = ["MovePlan", "MoveRefused", "apply", "plan", "texts", "words"]
