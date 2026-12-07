"""Claude Code flows (a skill with a ``yaml flow`` block and its agent files): list, open,
validate, save over the disk version only when it did not change, the conducting rules, and the
command that runs one in Claude Code. The studio never runs these flows."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ... import claude_sessions
from ...claude_code import doc as cc_doc
from ...claude_code import scan
from ...claude_code.agents import CCAgent, agent_text
from ...claude_code.block import CCFlow, write_skill
from ...claude_code.check import agent_issues, check, known_models
from ...claude_code.rules import put_rules, rules_state
from ...claude_code.view import from_view, to_view
from ...messages import msg
from ...publish import PrivateTermsError, check_public
from .common import Ctx, person_only

Value = str | int | float | bool


class ViewBody(BaseModel):
    spec: dict[str, Any]
    side: dict[str, Any] = Field(default_factory=dict)


class SaveBody(ViewBody):
    side: dict[str, Any]  # required: a body without it is not a Claude Code view
    base: str = Field(max_length=128)
    force: bool = False  # save over a disk change: the person confirmed (person_only)
    # agent name -> the content hash of its file when the editor read it (GET `agents[].hash`):
    # an agent file the save writes that the flow's stamp does not cover must still match it
    agent_base: dict[str, str] = Field(default_factory=dict, max_length=500)


class _Changed(Exception):
    """An agent file the save would write changed since the editor read it."""


class RunInputs(BaseModel):
    inputs: dict[str, Value] = Field(default_factory=dict, max_length=50)


def _load(name: str) -> scan.LoadedFlow:
    try:
        return scan.load(name)
    except LookupError as e:
        raise HTTPException(404, f"no Claude Code flow named {name}") from e
    except (OSError, ValueError) as e:  # the skill changed or went away while it was read
        raise HTTPException(409, f"the skill could not be read: {e}") from e


def _hash(path: Path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return "-"


def _hashes(lf: scan.LoadedFlow, only: set[Path] | None = None) -> dict[str, str]:
    """The content hash of every agent file the flow could use (user agents too); with `only`,
    of the agent files at those paths."""
    return {a.name: _hash(a.path) for a in lf.agents.values()
            if only is None or Path(a.path).resolve() in only}


def _description(lf: scan.LoadedFlow) -> str:
    d = cc_doc.get(lf.skill.doc, "description")
    return d if isinstance(d, str) else ""


def _agent_files(lf: scan.LoadedFlow) -> list[str]:
    """The stems of the root's agent files: a new agent never takes one (its name may differ)."""
    folder = scan.root_dir(lf.ref) / ".claude" / "agents"
    return sorted(p.stem for p in folder.glob("*.md")) if folder.is_dir() else []


def _agent_infos(lf: scan.LoadedFlow, only: set[Path] | None = None,
                 used: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    """The agents a step can use (the flow's root, then ~/.claude/agents): the picker, and the
    fields a step takes when it switches to one (no paths: the server builds them); with `only`,
    the agent files at those paths."""
    used = scan.used_by(lf.ref.root) if used is None else used
    return [{"name": a.name, "description": a.description, "model": a.model,
             "tools": list(a.tools), "body": a.body, "user": a.user,
             "shadows_user": a.shadows_user, "used_by": list(used.get(a.name, [])),
             "hash": _hash(a.path)}
            for a in lf.agents.values() if only is None or Path(a.path).resolve() in only]


def _body(lf: scan.LoadedFlow) -> dict[str, Any]:
    """What the editor draws: the view of the flow, its problems and the disk stamp."""
    assert lf.skill.flow is not None  # load() gives the last good flow of a broken block
    used = scan.used_by(lf.ref.root)
    spec, side = to_view(lf.skill.flow, lf.agents, lf.layout, lf.ref.name, _description(lf),
                         used, rules=rules_state(lf.skill.doc.body),
                         root=scan.root_dir(lf.ref))
    agents = _agent_infos(lf, used=used)
    return {"spec": spec, "side": side, "problems": lf.problems, "stamp": lf.stamp,
            "read_only": lf.read_only, "root": lf.ref.root,
            "skill_path": str(lf.ref.skill_dir / "SKILL.md"), "agents": agents,
            "agent_files": _agent_files(lf)}


def _from(lf: scan.LoadedFlow, body: ViewBody) -> tuple[CCFlow, dict[str, CCAgent], dict]:
    """The flow, the agents to write and the layout of the editor's view (ValueError when the
    view cannot become files). Paths come from the server's own agents, never from `side`."""
    try:
        return from_view(body.spec, body.side, lf.agents, root=scan.root_dir(lf.ref))
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"the view is not complete: {e!r}") from e


def _view_problem(e: Exception) -> dict[str, Any]:
    m = msg("cc.view_invalid", "{reason}", reason=str(e))
    return {"code": m.code, "msg": str(m), "params": m.to_json()["params"], "nodes": []}


def _read(path: Path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None


def _texts(lf: scan.LoadedFlow, body: ViewBody,
           agent_base: dict[str, str] | None = None) -> list[tuple[Path, str]]:
    """Every file the save changes, with its new text; nothing is written here. With
    `agent_base`, an existing agent file that the flow did not use when it was loaded (so its
    stamp does not cover it) must still have the hash the editor read, else `_Changed`."""
    try:
        flow, agents, layout = _from(lf, body)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    used = {s.agent for s in (lf.skill.flow.steps.values() if lf.skill.flow else []) if s.agent}
    known, cli_known = known_models()
    out: list[tuple[Path, str]] = []
    for a in agents.values():
        if a.user:
            continue  # read-only (from_view never returns one)
        text = agent_text(a)
        if text == _read(Path(a.path)):
            continue
        issues = agent_issues(a, known, cli_known)
        if issues:  # never a provider model or a studio tool in a Claude Code agent file
            m = issues[0]
            raise HTTPException(422, {"code": m.code, "msg": str(m), "params": m.to_json()["params"]})
        if agent_base is not None and a.name in lf.agents and a.name not in used                 and agent_base.get(a.name) != _hash(a.path):
            raise _Changed(a.name)
        out.append((Path(a.path), text))
    desc = body.spec.get("description", _description(lf))
    if not isinstance(desc, str):
        raise HTTPException(422, "the description is text")
    if flow != lf.skill.flow or desc != _description(lf):
        out.append((lf.ref.skill_dir / "SKILL.md",
                    write_skill(lf.skill, flow, lf.ref.name, desc)))
    # studio.json is the layout itself (positions per step + visual keys, see scan._layout):
    # keys of the file that are not steps stay; steps take the view's positions
    old_steps = lf.skill.flow.steps if lf.skill.flow else {}
    disk = {k: v for k, v in lf.layout.items() if k not in old_steps}
    data = {**disk, **layout}
    if data != lf.layout:
        out.append((lf.ref.skill_dir / scan.LAYOUT,
                    json.dumps(data, indent=2, ensure_ascii=False) + "\n"))
    return out


def _write(lf: scan.LoadedFlow, texts: list[tuple[Path, str]]) -> str:
    """Checks the private terms of a public root (nothing written on a match), then writes."""
    if lf.ref.public:
        try:
            for _, text in texts:
                check_public(text)
        except PrivateTermsError as e:
            m = msg("publish.private_terms",
                    "this flow is in a public repository and names private terms: {terms}",
                    terms=", ".join(e.terms))
            raise HTTPException(422, {"code": m.code, "msg": str(m),
                                      "params": m.to_json()["params"],
                                      "private_terms": e.terms}) from e
    for path, text in texts:
        cc_doc.atomic_write(path, text)
    return _load(lf.ref.name).stamp


_SPACE = re.compile(r'[\s"]')


def _command(lf: scan.LoadedFlow, inputs: dict[str, Any]) -> str:
    """`/<flow> key=value …` in the block's input order; a value with spaces is quoted."""
    known = lf.skill.flow.inputs if lf.skill.flow else {}
    unknown = [k for k in inputs if k not in known]
    if unknown:
        raise HTTPException(422, f"not inputs of this flow: {', '.join(unknown)}")
    parts = [f"/{lf.ref.name}"]
    for k in known:
        v = inputs.get(k)
        if v is None or v == "":
            continue
        if not isinstance(v, str | int | float | bool):
            raise HTTPException(422, f"{k}: a value is text, a number or true/false")
        text = ("true" if v else "false") if isinstance(v, bool) else str(v)
        if re.search(r"[\r\n\x00-\x08\x0b-\x1f\x7f]", text):
            raise HTTPException(422, f"{k}: a value is one line")
        if _SPACE.search(text) or text.endswith("\\"):
            text = '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
        parts.append(f"{k}={text}")
    return " ".join(parts)


def register(app: FastAPI, ctx: Ctx) -> None:
    csrf = ctx.csrf

    @app.get("/api/cc-flows")
    def list_cc() -> list[dict[str, Any]]:
        out = []
        for r in scan.scan():
            item: dict[str, Any] = {"name": r.name, "title": r.title, "root": r.root,
                                    "valid": r.valid, "public": r.public, "kind": "claude-code"}
            if r.error:
                item["error"] = r.error
            out.append(item)
        return out

    @app.get("/api/cc-flows/{name}")
    def get_cc(name: str) -> dict[str, Any]:
        return _body(_load(name))

    @app.get("/api/cc-flows/{name}/stamp")
    def stamp(name: str) -> dict[str, str]:
        return {"stamp": _load(name).stamp}

    @app.post("/api/cc-flows/{name}/validate")
    def validate(name: str, body: ViewBody) -> dict[str, Any]:
        lf = _load(name)
        try:
            flow, agents, _ = _from(lf, body)
        except ValueError as e:
            return {"problems": [_view_problem(e)]}
        root = scan.root_dir(lf.ref)
        problems = check(flow, {**lf.agents, **agents}, roots=[root])
        return {"problems": problems + [p for p in lf.problems if p["code"] == "cc.name_taken"]}

    @app.put("/api/cc-flows/{name}", dependencies=[Depends(csrf)])
    def save(name: str, body: SaveBody, request: Request) -> JSONResponse:
        if body.force:
            person_only(request)  # saving over a change made in Claude Code
        if body.spec.get("name") != name:  # a view of another flow never goes to these files
            raise HTTPException(422, f"the view is of another flow, not {name}")
        lf = _load(name)
        if lf.read_only:
            return JSONResponse({"detail": "read_only"}, status_code=409)
        if lf.stamp != body.base and not body.force:
            return JSONResponse({"detail": "changed", "disk": _body(lf)}, status_code=409)
        try:
            texts = _texts(lf, body, None if body.force else body.agent_base)
        except _Changed:  # an agent this edit newly uses changed in Claude Code
            return JSONResponse({"detail": "changed", "disk": _body(lf)}, status_code=409)
        stamp = _write(lf, texts)
        # only the agent files this save wrote: their hashes and fields as written (a later
        # switch back to one takes these, never the fields read at open); an agent it did not
        # write keeps the hash of the fields the editor read (else a later switch to it would go
        # over a newer Claude Code edit without a conflict)
        after = _load(name)
        wrote = {Path(p).resolve() for p, _ in texts}
        return JSONResponse({"stamp": stamp, "agent_base": _hashes(after, wrote),
                             "agents": _agent_infos(after, wrote),
                             "agent_files": _agent_files(after)})

    @app.post("/api/cc-flows/{name}/rules", dependencies=[Depends(csrf)])
    def rules(name: str) -> dict[str, str]:
        lf = _load(name)
        if lf.read_only:
            raise HTTPException(409, "read_only")
        d = lf.skill.doc
        text = cc_doc.render(replace(d, body=put_rules(d.body)))
        return {"stamp": _write(lf, [(lf.ref.skill_dir / "SKILL.md", text)])}

    def _inputs(raw: str) -> dict[str, Any]:
        try:
            got = json.loads(raw or "{}")
        except ValueError as e:
            raise HTTPException(400, "inputs: a JSON object") from e
        if not isinstance(got, dict):
            raise HTTPException(400, "inputs: a JSON object")
        return got

    @app.get("/api/cc-flows/{name}/run-command")
    def run_command(name: str, inputs: str = "") -> dict[str, str]:
        lf = _load(name)
        return {"command": _command(lf, _inputs(inputs)), "cwd": str(scan.root_dir(lf.ref))}

    @app.post("/api/cc-flows/{name}/terminal", dependencies=[Depends(csrf)])
    def terminal(name: str, body: RunInputs, request: Request) -> dict[str, Any]:
        person_only(request)
        lf = _load(name)
        command, cwd = _command(lf, body.inputs), str(scan.root_dir(lf.ref))
        try:
            claude_sessions.open_terminal_prompt(cwd, command)
        except (OSError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, "command": command, "cwd": cwd}
