"""Validation of a Claude Code flow against its agent files."""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from ..messages import Msg, msg
from .agents import CC_MODELS, CC_TOOLS, CCAgent
from .block import CCFlow

_CLAUDE_ID = re.compile(r"^claude-[a-z0-9-]+$")


def _known_models() -> list[str]:
    from .. import cli_models
    return [*CC_MODELS, *cli_models.summary()["extra"]]


def _problem(m: Msg, nodes: list[str]) -> dict[str, Any]:
    return {"code": m.code, "msg": str(m), "params": m.to_json()["params"], "nodes": nodes}


def _model_ok(model: str, known: Collection[str], cli_known: bool) -> bool:
    if "/" in model:  # a provider-prefixed model is not a Claude Code model
        return False
    if model in known:
        return True
    return not cli_known and bool(_CLAUDE_ID.match(model))


def known_models(models: Collection[str] | None = None) -> tuple[list[str], bool]:
    """The model names an agent file may use, and whether the CLI's exact ids are known."""
    if models is None:
        known = _known_models()
        return known, len(known) > len(CC_MODELS)
    known = list(models)
    return known, any(m not in CC_MODELS for m in known)


def agent_issues(a: CCAgent, known: Collection[str], cli_known: bool) -> list[Msg]:
    """What is wrong in an agent file's tools and model (unknown tool, unknown model)."""
    out = [msg("cc.tool_unknown", "{agent} lists an unknown tool: {tool}", agent=a.name, tool=t)
           for t in a.tools if t not in CC_TOOLS and not t.startswith("mcp__")]
    if a.model and not _model_ok(a.model, known, cli_known):
        out.append(msg("cc.model_unknown", "{agent} uses an unknown model: {model}",
                       agent=a.name, model=a.model))
    return out


def check(flow: CCFlow, agents: dict[str, CCAgent], models: Collection[str] | None = None,
          roots: Sequence[Path] = ()) -> list[dict[str, Any]]:
    """Every problem of the flow as `{code, msg, params, nodes}` (the shape of the editor's
    validation). `models` = the known model names (default: the aliases + the CLI's ids); with no
    exact id known, any `claude-*` id is accepted. `roots` tells an unreadable agent file from a
    missing one."""
    known, cli_known = known_models(models)
    out: list[dict[str, Any]] = []
    steps = flow.steps

    for sid, step in steps.items():
        if step.agent is None:
            continue
        a = agents.get(step.agent)
        if a is None:
            if any((Path(r) / ".claude" / "agents" / f"{step.agent}.md").is_file() for r in roots):
                out.append(_problem(msg("cc.agent_unreadable",
                                        "the agent file of {agent} could not be read",
                                        agent=step.agent), [sid]))
            else:
                out.append(_problem(msg("cc.agent_missing", "{agent} is not an agent file",
                                        agent=step.agent), [sid]))
            continue
        out.extend(_problem(m, [sid]) for m in agent_issues(a, known, cli_known))

    ends_ok: list[tuple[str, str]] = []
    for e in flow.edges:
        bad = [x for x in (e.from_, e.to) if x not in steps]
        if bad:
            out.append(_problem(msg("cc.edge_step", "an edge uses {step}, which is not a step",
                                    step=bad[0]), []))
            continue
        ends_ok.append((e.from_, e.to))
        src = steps[e.from_]
        if e.on is not None and src.gate != "human":
            out.append(_problem(msg("cc.on_needs_human",
                                    "{step} has an edge with on, but only a human gate has them",
                                    step=e.from_), [e.from_]))
        if src.gate == "stop":
            out.append(_problem(msg("cc.stop_has_out",
                                    "{step} is a stop gate: nothing can follow it", step=e.from_),
                                [e.from_]))

    for sid, step in steps.items():
        if step.gate == "human" and not any(
                e.from_ == sid and e.on == "approve" for e in flow.edges):
            out.append(_problem(msg("cc.human_no_approve",
                                    "{step} is a human gate with no edge on approve", step=sid),
                                [sid]))

    if steps:
        first = next(iter(steps))
        seen = {first}
        todo = deque([first])
        while todo:
            cur = todo.popleft()
            for a, b in ends_ok:
                if a == cur and b not in seen:
                    seen.add(b)
                    todo.append(b)
        lost = [s for s in steps if s not in seen]
        if lost:
            out.append(_problem(msg("cc.unreachable",
                                    "these steps are not reachable from {first}: {steps}",
                                    first=first, steps=", ".join(lost)), lost))

    keys = [k for k, i in flow.inputs.items() if i.key]
    if len(keys) > 1:
        out.append(_problem(msg("cc.key_twice", "only one input can be the key: {inputs}",
                                inputs=", ".join(keys)), []))
    return out
