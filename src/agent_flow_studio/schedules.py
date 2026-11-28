"""Schedules: a flow that runs by itself at set times (stage 1: inside the running studio).

A schedule lives on this machine, never in the flow (flows can be public or travel in a
repository; times, environments and registrations belong to one machine):
`~/.agent-flow-studio/schedules/<workspace>.yaml` (or `AFS_SCHEDULES_DIR`). Its state (last check,
last fire, missed times) is machine state per workspace: `runs/@<ws>/.schedules/state.json`.

Times are the machine's local time through the operating system's own rules (no time-zone
database): a daily 09:00 stays 09:00 across a change of summer time; a time inside the hour
skipped in spring runs one hour later that day (01:30 → 02:30); a time that happens twice in
autumn runs once, the first time; "every N" counts in real time from the schedule's anchor, so a
change of summer time does not move it.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .messages import MsgError, msg

MIN_EVERY = 5 * 60  # seconds: "every N" never faster than every 5 minutes
TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class When(_Strict):
    """daily: every day at `time` · weekly: on `days` at `time` · every: each `every` `unit`."""
    kind: Literal["daily", "weekly", "every"]
    time: str = "09:00"
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(default_factory=list)
    every: int = Field(default=1, ge=1, le=10_000)
    unit: Literal["minutes", "hours"] = "hours"

    @model_validator(mode="after")
    def _check(self) -> When:
        errors = []
        if self.kind in ("daily", "weekly") and not TIME.fullmatch(self.time):
            errors.append(msg("schedule.time_invalid", "time: {time} is not a time of day (HH:MM, 00:00–23:59)",
                              time=repr(self.time)))
        if self.kind == "weekly" and not self.days:
            errors.append(msg("schedule.days_empty", "weekly: choose at least one day"))
        if self.kind == "every" and self.seconds() < MIN_EVERY:
            errors.append(msg("schedule.every_too_small", "every: at least every 5 minutes"))
        if errors:
            raise MsgError(*errors)
        return self

    def seconds(self) -> int:
        return self.every * (60 if self.unit == "minutes" else 3600)


class InputSource(_Strict):
    """Where one flow input of a scheduled run comes from: a fixed value, or an output of the last
    finished run of another flow (`flow` + `output` = "agent.output")."""
    value: Any = None
    flow: str | None = None
    output: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")

    @model_validator(mode="after")
    def _one(self) -> InputSource:
        if (self.flow is None) != (self.output is None):
            raise MsgError(msg("schedule.input_from", "an input from a run needs both the flow and its output"))
        return self


class Schedule(_Strict):
    id: str = Field(pattern=ID.pattern)
    flow: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=80)
    enabled: bool = True
    mode: Literal["studio"] = "studio"  # stage 3 adds "system" (the Windows Task Scheduler / cron)
    env: str | None = Field(default=None, max_length=40)
    when: When
    inputs: dict[str, InputSource] = Field(default_factory=dict)
    missed: Literal["ask"] = "ask"
    # what to tell the person: problems (a failure or a wait reaches "Needs you"), always (also a
    # notice when a run ends well), never (nothing beyond the run's own history)
    notice: Literal["problems", "always", "never"] = "problems"
    anchor: float = Field(default_factory=time.time)  # "every N" counts from here

    @field_validator("inputs")
    @classmethod
    def _no_secrets(cls, v: dict[str, InputSource]) -> dict[str, InputSource]:
        from .connections.model import _SECRET_LIKE
        for name, src in v.items():
            if isinstance(src.value, str) and _SECRET_LIKE.search(src.value):
                raise MsgError(msg("schedule.secret_value", "input {name}: this looks like a secret; "
                                   "secrets stay in environment variables or the keyring", name=name))
        return v


# --- times ----------------------------------------------------------------------------------
def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts)  # naive local time (the OS applies summer time)


def _at(day: datetime, hhmm: str) -> float:
    """The timestamp of `hhmm` on that local day (fold=0: in the spring gap, the same minute one
    hour later; in the autumn repeat, the first one)."""
    h, m = (int(x) for x in hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0, fold=0).timestamp()


def next_after(when: When, after: float, anchor: float = 0.0) -> float:
    """The first time strictly after `after` (a timestamp) when the schedule runs."""
    if when.kind == "every":
        step = when.seconds()
        if after < anchor:
            return anchor
        k = int((after - anchor) // step) + 1
        return anchor + k * step
    day = _local(after).replace(hour=0, minute=0, second=0, microsecond=0)
    wanted = None if when.kind == "daily" else {DAYS.index(d) for d in when.days}
    for i in range(9):
        d = day + timedelta(days=i)
        if wanted is not None and d.weekday() not in wanted:
            continue
        ts = _at(d, when.time)
        if ts > after:
            return ts
    raise ValueError("no next time")  # not reached: a week has every day


def occurrences(when: When, start: float, end: float, anchor: float = 0.0, limit: int = 1000) -> list[float]:
    """The times in (start, end], at most `limit`."""
    out: list[float] = []
    t = start
    while len(out) < limit:
        t = next_after(when, t, anchor)
        if t > end:
            break
        out.append(t)
    return out


def describe_next(when: When, after: float, anchor: float, n: int = 5) -> list[float]:
    out, t = [], after
    for _ in range(n):
        t = next_after(when, t, anchor)
        out.append(t)
    return out


# --- storage --------------------------------------------------------------------------------
def schedules_dir() -> Path:
    return Path(os.getenv("AFS_SCHEDULES_DIR", Path.home() / ".agent-flow-studio" / "schedules"))


def schedules_file(workspace: str) -> Path:
    return schedules_dir() / f"{workspace}.yaml"


def _raw(workspace: str) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(schedules_file(workspace).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    items = raw.get("schedules") if isinstance(raw, dict) else None
    return {str(k): v for k, v in items.items()} if isinstance(items, dict) else {}


def load_all(workspace: str) -> dict[str, Schedule]:
    """The schedules of a workspace; a broken entry is left out (it never stops the others) and
    kept in the file as it is (`broken`)."""
    out: dict[str, Schedule] = {}
    for sid, body in _raw(workspace).items():
        try:
            out[sid] = Schedule.model_validate({**(body or {}), "id": sid})
        except (ValueError, TypeError):
            continue
    return out


def broken(workspace: str) -> dict[str, str]:
    """The entries of the file that are not valid schedules (edited by hand, or from a newer
    studio), with the reason: listed apart, and written back unchanged on every save."""
    out: dict[str, str] = {}
    for sid, body in _raw(workspace).items():
        try:
            Schedule.model_validate({**(body if isinstance(body, dict) else {}), "id": sid})
        except (ValueError, TypeError) as e:
            out[sid] = str(e).splitlines()[0][:200] if str(e) else "invalid"
    return out


def save_all(workspace: str, items: dict[str, Schedule], drop: set[str] | None = None) -> None:
    """Writes the schedules; entries that are not valid stay as they are, unless in `drop`."""
    f = schedules_file(workspace)
    f.parent.mkdir(parents=True, exist_ok=True)
    raw = _raw(workspace)
    keep = {sid: raw[sid] for sid in broken(workspace) if sid not in items and sid not in (drop or set())}
    body = {"version": 1, "schedules": {**keep, **{
        sid: s.model_dump(mode="json", exclude={"id"}, exclude_none=True) for sid, s in items.items()}}}
    body["schedules"] = dict(sorted(body["schedules"].items()))
    tmp = f.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump(body, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, f)


def new_id(taken: set[str]) -> str:
    """A short id (the run ids already carry the flow's name)."""
    while True:
        sid = uuid.uuid4().hex[:4]
        if sid not in taken and not sid.isdigit():
            return sid


def run_id(flow: str, sid: str, when: float) -> str:
    """The id of a scheduled run: <flow>-s<id>-<YYYYMMDD-HHMM> (shortened to fit 40 characters)."""
    stamp = _local(when).strftime("%Y%m%d-%H%M")
    head = f"{flow}-s{sid}"[: 40 - len(stamp) - 1]
    return f"{head}-{stamp}"


# --- state (machine state per workspace) --------------------------------------------------------
def state_file(runs_dir: Path) -> Path:
    return runs_dir / ".schedules" / "state.json"


def load_state(runs_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads(state_file(runs_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(runs_dir: Path, state: dict[str, Any]) -> None:
    f = state_file(runs_dir)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass  # the schedules still run; the state comes back on the next save


def due_between(when: When, start: float, end: float, anchor: float = 0.0) -> tuple[int, float | None, float | None]:
    """How many times fall in (start, end], the first and the last (counted, never listed: a
    studio closed for a month with "every 5 minutes" has thousands)."""
    if end <= start:
        return 0, None, None
    if when.kind == "every":
        first = next_after(when, start, anchor)
        if first > end:
            return 0, None, None
        step = when.seconds()
        n = int((end - first) // step) + 1
        return n, first, first + (n - 1) * step
    times = occurrences(when, start, end, anchor, limit=100_000)  # at most one a day
    return len(times), (times[0] if times else None), (times[-1] if times else None)


def uses_auto(spec: Any) -> bool:
    """A flow (or one of its agents) with `auto` autonomy: never started by a schedule (nobody
    would see its writes go)."""
    return spec.autonomy == "auto" or any(getattr(a, "autonomy", None) == "auto"
                                          for a in spec.agents.values())
