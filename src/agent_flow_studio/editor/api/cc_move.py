"""Move to Claude Code: the plan of moving a studio flow (nothing written) and the move itself
(a person in the editor page only)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from ...builder.spec import FlowSpec
from ...claude_code import move, scan
from ...messages import msg
from ...publish import PrivateTermsError
from .common import Ctx, _disk_prompts, _flow_dir, person_only


class MoveBody(BaseModel):
    root: str = Field(min_length=1, max_length=40)


def _plan(d: Path, root: str) -> move.MovePlan:
    try:
        raw = yaml.safe_load((d / "flow.yaml").read_text(encoding="utf-8")) or {}
        spec = FlowSpec.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError, AttributeError) as e:
        raise HTTPException(422, f"the flow is not valid: {str(e).splitlines()[0][:200]}") from e
    if spec.moved_to:
        raise HTTPException(409, f"the flow was moved to {spec.moved_to}")
    try:
        return move.plan(spec, _disk_prompts(d), root)
    except KeyError as e:
        raise HTTPException(422, f"{root!r} is not a root of this workspace") from e


def _json(p: move.MovePlan) -> dict[str, Any]:
    return {
        "files": p.files,
        "flow": {"version": 1, **p.flow.model_dump(by_alias=True, exclude_defaults=True)},
        "agents": [{"name": a.name, "description": a.description, "tools": a.tools,
                    "model": a.model, "path": str(a.path)} for a in p.agents],
        "lost": p.lost, "when_from_if": p.when_from_if, "moved_to": move.moved_to(p),
    }


def register(app: FastAPI, ctx: Ctx) -> None:
    @app.post("/api/flows/{name}/to-claude-code")
    def to_cc_plan(name: str, body: MoveBody) -> dict[str, Any]:
        return _json(_plan(_flow_dir(ctx.fb(), name), body.root))

    @app.post("/api/flows/{name}/to-claude-code/apply", dependencies=[Depends(ctx.csrf)])
    def to_cc_apply(name: str, body: MoveBody, request: Request) -> dict[str, str]:
        person_only(request)
        d = _flow_dir(ctx.fb(), name)
        p = _plan(d, body.root)
        skill = Path(p.files[-1]["path"]).parent
        try:
            move.apply(p, d, public=scan._in_public_repo(skill / "SKILL.md"))
        except move.MoveRefused as e:
            raise HTTPException(409, {**e.item, "paths": e.paths}) from e
        except PrivateTermsError as e:
            m = msg("publish.private_terms",
                    "this flow is in a public repository and names private terms: {terms}",
                    terms=", ".join(e.terms))
            raise HTTPException(422, {"code": m.code, "msg": str(m),
                                      "params": m.to_json()["params"],
                                      "private_terms": e.terms}) from e
        return {"name": p.name}
