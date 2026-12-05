"""Settings of the studio on this machine (`~/.agent-flow-studio/settings.yaml`, never in git).

- `model`: the studio's default model. The chain is agent → flow → workspace → studio →
  `AFS_MODEL` → the Claude CLI default; the person sets it in the editor's Studio window.
- `skills_off`: the skills turned off for the studio's own workspace (`studio`). Other
  workspaces start at their own `workspace.yaml`.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class StudioSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")  # a newer studio's keys do not break an older one
    model: str | None = None
    skills_off: list[str] = Field(default_factory=list)


def settings_file() -> Path:
    return Path(os.getenv("AFS_SETTINGS_FILE",
                          Path.home() / ".agent-flow-studio" / "settings.yaml"))


def load() -> StudioSettings:
    """The saved settings; a missing or broken file gives the defaults."""
    try:
        data = yaml.safe_load(settings_file().read_text(encoding="utf-8")) or {}
        return StudioSettings.model_validate(data if isinstance(data, dict) else {})
    except (OSError, ValueError, yaml.YAMLError):
        return StudioSettings()


def save(s: StudioSettings) -> None:
    f = settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    data = s.model_dump(mode="json", exclude_defaults=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text("# Agent Flow Studio settings of this machine (no secrets).\n"
                   + yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    os.replace(tmp, f)
