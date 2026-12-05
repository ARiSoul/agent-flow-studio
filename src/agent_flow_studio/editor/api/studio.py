"""The studio's settings on this machine (`studio_settings.py`): its default model and the
skills turned off for the studio's own workspace."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import ValidationError

from ... import cli_models, providers, studio_settings
from ...builder.catalog import MODELS
from ...builder.compile import model_ref
from ...config import settings
from .common import Ctx, _audit_event


def _out() -> dict[str, Any]:
    s = studio_settings.load()
    return {"settings": s.model_dump(mode="json"), "file": str(studio_settings.settings_file()),
            "env_model": settings.model,  # AFS_MODEL: under the studio's model in the chain
            "models": cli_models.with_extra(MODELS) + [
                f"{pv['name']}/{m}" for pv in providers.summary()
                if not pv.get("error") for m in pv["models"]],
            "cli_models": cli_models.summary()}


def register(app: FastAPI, ctx: Ctx) -> None:
    @app.get("/api/studio-settings")
    def studio_get() -> dict[str, Any]:
        return _out()

    @app.put("/api/studio-settings", dependencies=[Depends(ctx.csrf)])
    def studio_put(body: dict[str, Any]) -> dict[str, Any]:
        data = {**studio_settings.load().model_dump(mode="json"),
                **{k: v for k, v in body.items() if k in ("model", "skills_off")}}
        try:
            s = studio_settings.StudioSettings.model_validate(data)
            if s.model:
                providers.split(s.model, providers.load())
        except ValidationError as e:
            raise HTTPException(422, {"msg": "; ".join(x["msg"] for x in e.errors())}) from e
        except providers.ProviderError as e:
            raise HTTPException(422, {"msg": str(e)}) from e
        s.model = (s.model or "").strip() or None
        studio_settings.save(s)
        _audit_event("studio_settings", fields=sorted(body))
        return _out() | {"default": dict(zip(("model", "from"), model_ref(None)))}
