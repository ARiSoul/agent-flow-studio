"""Skills: every skill the current workspace's agents could have (the workspace's, its roots' and
this machine's Claude Code skills), the top level's off list, and Refresh of the machine's ones."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI

from ... import skills, studio_settings, workspaces
from .common import Ctx, _audit_event

SHORT = 300  # the description the editor shows (the agents get theirs from the cache)


def listing(level: str = "") -> dict[str, Any]:
    """`level="studio"`: the studio's own workspace (the Studio window), whatever is open."""
    ws = workspaces.STUDIO_WS if level == "studio" else workspaces.current()
    data = skills.machine()
    studio = ws.studio or ws.spec is None
    return {
        "skills": [{k: v for k, v in s.items() if k in ("name", "source", "plugin", "root")}
                   | {"description": s["description"][:SHORT]} for s in skills.available(ws)],
        # the level above the flows: the studio's own workspace or this workspace
        "top": {"level": "studio" if studio else "workspace", "name": ws.name,
                "off": studio_settings.load().skills_off if studio else list(ws.spec.skills_off)},
        "built": data.get("built"), "sources": data.get("sources", []),
    }


def register(app: FastAPI, ctx: Ctx) -> None:
    @app.get("/api/skills")
    def skills_list(level: str = "") -> dict[str, Any]:
        return listing(level)

    @app.post("/api/skills/refresh", dependencies=[Depends(ctx.csrf)])
    def skills_refresh(level: str = "") -> dict[str, Any]:
        found = skills.refresh()
        _audit_event("skills_refresh", count=found["count"], added=len(found["added"]),
                     removed=len(found["removed"]))
        return listing(level) | {"refresh": found}
