"""The models of this machine's Claude Code, as its CLI says when it starts (no model call).

The CLI's initialize answer lists the models it accepts: `default` (what a session with no model
runs on), the aliases (`opus`, `sonnet`…) and other model ids, each with the exact model it
resolves to. The studio asks once when the editor starts and keeps the list in
`~/.agent-flow-studio/cli_models.json` (`AFS_CLI_MODELS_FILE`), so every model field can say the
real model, also an inherited one. Only the models are kept: never the account the CLI reports.
`AFS_CLI_MODELS_OFF=1` (tests) never starts the CLI.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

PROBE_SECONDS = 30.0


def cache_file() -> Path:
    env = os.getenv("AFS_CLI_MODELS_FILE")
    return Path(env) if env else Path.home() / ".agent-flow-studio" / "cli_models.json"


def off() -> bool:
    return os.getenv("AFS_CLI_MODELS_OFF") == "1"


def _clean(models: Any) -> list[dict[str, str]]:
    out = []
    for m in models if isinstance(models, list) else []:
        if not isinstance(m, dict) or not isinstance(m.get("value"), str):
            continue
        out.append({"value": m["value"], "resolved": str(m.get("resolvedModel") or m["value"]),
                    "name": str(m.get("displayName") or ""),
                    "description": str(m.get("description") or "")[:200]})
    return out


def load() -> dict[str, Any] | None:
    try:
        data = json.loads(cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    models = _clean([{"value": m.get("value"), "resolvedModel": m.get("resolved"),
                      "displayName": m.get("name"), "description": m.get("description")}
                     for m in data.get("models") or [] if isinstance(m, dict)])
    return {"checked": data.get("checked"), "models": models} if models else None


def save(models: list[dict[str, str]]) -> dict[str, Any]:
    data = {"checked": time.strftime("%Y-%m-%dT%H:%M:%S"), "models": models}
    f = cache_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=f.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=1)
    os.replace(tmp, f)
    return data


async def probe() -> dict[str, Any] | None:
    """Starts the CLI as the studio's sessions do (no settings, no tools), reads its models and
    keeps them. None when the CLI cannot be asked (the cached list stays)."""
    if off():
        return None
    import asyncio

    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

    options = ClaudeAgentOptions(setting_sources=[], tools=[], permission_mode="dontAsk")

    async def ask() -> dict[str, Any]:
        async with ClaudeSDKClient(options) as client:
            return await client.get_server_info() or {}

    try:
        info = await asyncio.wait_for(ask(), PROBE_SECONDS)
    except Exception:  # noqa: BLE001 - no CLI, not signed in, a slow start: keep the old list
        return None
    models = _clean(info.get("models"))
    return save(models) if models else None


FAMILIES = ("fable", "opus", "sonnet", "haiku")


def _order(model: str) -> tuple[int, list[int], str]:
    """By family (Fable, Opus, Sonnet, Haiku, then others), newest version first."""
    fam = next((i for i, f in enumerate(FAMILIES) if f"-{f}-" in f"-{model}-"), len(FAMILIES))
    nums = [int(n) for n in re.findall(r"\d+", model)][:3]
    return fam, [-n for n in nums + [0] * (3 - len(nums))], model  # 5-2 before 5-1 before 5


def fixed_ids(ms: list[dict[str, str]]) -> list[str]:
    """Every exact model id the CLI knows (also the ones its aliases stand for), sorted."""
    aliases = {m["value"] for m in ms if m["value"] != m["resolved"]}
    ids = {m["resolved"] for m in ms if m["value"] != "default"} - aliases
    return sorted(ids, key=_order)


def summary() -> dict[str, Any]:
    """For the editor: the model a session with no model runs on (`default`), what each name
    resolves to, the display names, and the other model ids the CLI accepts."""
    data = load()
    if not data:
        return {"default": None, "resolve": {}, "names": {}, "extra": [], "checked": None}
    ms = data["models"]
    default = next((m["resolved"] for m in ms if m["value"] == "default"), None)
    return {"default": default,
            "resolve": {m["value"]: m["resolved"] for m in ms if m["value"] != "default"},
            "names": {m["resolved"]: m["name"] for m in ms if m["name"] and m["value"] != "default"},
            "extra": fixed_ids(ms),
            "checked": data.get("checked")}


def with_extra(models: list[str]) -> list[str]:
    """`models` (the aliases) and then the other model ids the CLI accepts."""
    return [*models, *(m for m in summary()["extra"] if m not in models)]
