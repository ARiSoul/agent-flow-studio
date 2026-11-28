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

from . import cron
from .messages import MsgError, msg

CRON_COUNT = 5000  # missed cron times are counted up to this many
MIN_EVERY = 5 * 60  # seconds: "every N" never faster than every 5 minutes
TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
def risky_pattern(p: str) -> bool:
    """A repeat over a group that repeats or has alternatives inside it ((a+)+, ((a*))*,
    (a|aa)+, (x{2}){3}): such a pattern can take for ever on some texts."""
    stack: list[bool] = []  # per open group: has a repeat or "|" inside
    i = 0
    while i < len(p):
        c = p[i]
        if c == "\\":
            i += 2
            continue
        if c == "[":  # a character class: nothing inside repeats
            j = i + 1
            while j < len(p) and p[j] != "]":
                j += 2 if p[j] == "\\" else 1
            i = j + 1
            continue
        if c == "(":
            stack.append(False)
        elif c == ")" and stack:
            inner = stack.pop()
            if stack:
                stack[-1] = stack[-1] or inner
            if inner and i + 1 < len(p) and p[i + 1] in "+*{":
                return True
            if i + 1 < len(p) and p[i + 1] in "+*{" and stack:
                stack[-1] = True
        elif c in "+*{|" and stack:
            stack[-1] = True
        i += 1
    return False


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class When(_Strict):
    """daily: every day at `time` · weekly: on `days` at `time` · every: each `every` `unit` ·
    cron: a 5-field cron expression (`cron.py`), at most every 5 minutes."""
    kind: Literal["daily", "weekly", "every", "cron"]
    cron: str = Field(default="", max_length=120)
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
            errors.append(msg("schedule.every_too_small", "every: at least 5 minutes between runs"))
        if self.kind == "cron":
            try:
                if cron.parse(self.cron).min_gap() < MIN_EVERY // 60:
                    errors.append(msg("schedule.cron_too_often", "cron: at least 5 minutes between runs"))
            except cron.CronError as e:
                errors.append(msg("schedule.cron_invalid", "cron: {reason}", reason=str(e)))
        if errors:
            raise MsgError(*errors)
        return self

    def seconds(self) -> int:
        return self.every * (60 if self.unit == "minutes" else 3600)


class InputSource(_Strict):
    """Where one flow input of a scheduled run comes from: a fixed value; an output of the last
    finished run of another flow (`flow` + `output` = "agent.output"); or a value read just
    before the run with a connector's **read** action (`connector` + `action` + fixed `params`,
    `field` = a path in its result such as `items[].price`, optional `match` = a regular
    expression whose first group is the value). No model takes part."""
    value: Any = None
    flow: str | None = None
    output: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
    connector: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    action: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,39}$")
    params: dict[str, str] = Field(default_factory=dict)
    field: str | None = Field(default=None, max_length=200)
    match: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one(self) -> InputSource:
        if (self.flow is None) != (self.output is None):
            raise MsgError(msg("schedule.input_from", "an input from a run needs both the flow and its output"))
        if (self.connector is None) != (self.action is None) or (self.connector and not self.field):
            raise MsgError(msg("schedule.input_action", "an input read by a connector needs the "
                               "connector, its action and the field to take"))
        if self.flow and self.connector:
            raise MsgError(msg("schedule.input_two", "an input comes from one place: a run or a connector"))
        if self.match:
            if risky_pattern(self.match):
                raise MsgError(msg("schedule.input_match", "match: not a regular expression: {reason}",
                                   reason="a repeated group inside a repeat (like (a+)+) can take for ever"))
            try:
                re.compile(self.match)
            except re.error as e:
                raise MsgError(msg("schedule.input_match", "match: not a regular expression: {reason}",
                                   reason=str(e))) from e
        return self

    def kind(self) -> str:
        return "action" if self.connector else "run" if self.flow else "value"

    def dump(self) -> dict[str, Any]:
        """Only what is set (a fixed value has no empty `params`)."""
        return self.model_dump(mode="json", exclude_none=True, exclude_defaults=True)             | ({"value": self.value} if self.kind() == "value" else {})


PLACEHOLDERS = {"flow", "title", "status", "run", "when", "link"}


class NoticeAction(_Strict):
    """The pre-approved message of a schedule: a connector action and its parameter texts with
    {flow} {title} {status} {run} {when} {link} filled in when a run ends."""
    connector: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    action: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    params: dict[str, str] = Field(default_factory=dict)
    on: Literal["problems", "always"] = "problems"
    approval: str | None = Field(default=None, max_length=128)

    @field_validator("params")
    @classmethod
    def _texts(cls, v: dict[str, str]) -> dict[str, str]:
        from .connections.model import _SECRET_LIKE
        for k, text in v.items():
            if len(text) > 1000:
                raise MsgError(msg("schedule.notice_long", "notice {name}: at most 1000 characters",
                                   name=k))
            unknown = set(re.findall(r"\{([^{}]*)\}", text)) - PLACEHOLDERS
            if unknown:
                raise MsgError(msg("schedule.notice_placeholder", "notice {name}: unknown {{{names}}}; "
                                   "use {{flow}} {{title}} {{status}} {{run}} {{when}} {{link}}",
                                   name=k, names=", ".join(sorted(unknown))))
            if _SECRET_LIKE.search(text):
                raise MsgError(msg("schedule.secret_value", "input {name}: this looks like a secret; "
                                   "secrets stay in environment variables or the keyring", name=k))
        return v

    def canon(self) -> str:
        """What the approval covers: the connector, the action, the texts and when."""
        return json.dumps({"c": self.connector, "a": self.action, "p": self.params, "on": self.on},
                          sort_keys=True, ensure_ascii=False)


class Schedule(_Strict):
    def dump(self, **kw: Any) -> dict[str, Any]:
        """As saved and as the API gives it: inputs with only what is set."""
        out = self.model_dump(mode="json", exclude_none=True, **kw)
        out["inputs"] = {k: v.dump() for k, v in self.inputs.items()}
        return out

    id: str = Field(pattern=ID.pattern)
    flow: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=80)
    enabled: bool = True
    # studio: runs while the studio is open · system: also with it closed (a Windows Task
    # Scheduler task, registered only when the person confirms; system_tasks.py)
    mode: Literal["studio", "system"] = "studio"
    env: str | None = Field(default=None, max_length=40)
    when: When
    inputs: dict[str, InputSource] = Field(default_factory=dict)
    missed: Literal["ask"] = "ask"
    # what to tell the person: problems (a failure or a wait reaches "Needs you"), always (also a
    # notice when a run ends well), never (nothing beyond the run's own history)
    notice: Literal["problems", "always", "never"] = "problems"
    desktop: bool = False  # also as a desktop notification (Windows toast)
    lang: Literal["en", "pt", "es"] = "en"  # the person's language when saved (desktop notices)
    # a message sent with a connector when a run ends (as `on` says), only that action and those
    # texts, approved by the person (an HMAC with a key in the keyring: editing the file by
    # hand does not approve it)
    notice_action: NoticeAction | None = None
    anchor: float = Field(default_factory=time.time)  # "every N" counts from here

    @field_validator("inputs")
    @classmethod
    def _no_secrets(cls, v: dict[str, InputSource]) -> dict[str, InputSource]:
        from .connections.model import _SECRET_LIKE
        for name, src in v.items():
            texts = [src.value] if isinstance(src.value, str) else []
            texts += list(src.params.values())
            if any(_SECRET_LIKE.search(x) for x in texts):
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
    if when.kind == "cron":
        ts = next(cron.times(cron.parse(when.cron), after), None)
        if ts is None:
            raise ValueError("no next time")
        return ts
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
        sid: s.dump(exclude={"id"}) for sid, s in items.items()}}}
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
    if when.kind == "cron":  # one pass over the days (a month of "*/5" is 8 640 times)
        n, first, last = 0, None, None
        for ts in cron.times(cron.parse(when.cron), start, end):
            n, first, last = n + 1, first if first is not None else ts, ts
            if n >= CRON_COUNT:  # after a long closure: "more than" is enough to ask
                break
        return n, first, last
    times = occurrences(when, start, end, anchor, limit=100_000)  # at most one a day
    return len(times), (times[0] if times else None), (times[-1] if times else None)


def uses_auto(spec: Any) -> bool:
    """A flow (or one of its agents) with `auto` autonomy: never started by a schedule (nobody
    would see its writes go)."""
    return spec.autonomy == "auto" or any(getattr(a, "autonomy", None) == "auto"
                                          for a in spec.agents.values())


# --- the pre-approved notice --------------------------------------------------------------------
KEY_NAME = "schedules/notice-key"


def _approval_key() -> bytes:
    """A random key kept in the keyring (never in a file): only the studio can approve."""
    import secrets

    from .connections import store
    kr = store._keyring()
    key = kr.get_password(store.SERVICE, KEY_NAME)
    if not key:
        key = secrets.token_hex(32)
        kr.set_password(store.SERVICE, KEY_NAME, key)
    return key.encode()


def _covered(n: NoticeAction, sid: str, workspace: str) -> str:
    """What an approval covers: the message, the schedule, the workspace, and the connector
    action as defined now (method, path, body, access, the connector's environment and address):
    a changed definition needs a new approval."""
    from .connections import store
    conn = store.load().get(n.connector)
    act = conn.actions.get(n.action) if conn else None
    definition = {"action": act.model_dump(mode="json") if act else None,
                  "env": getattr(conn, "environment", None), "base": getattr(conn, "base_url", None)}
    return json.dumps({"n": n.canon(), "s": sid, "w": workspace, "d": definition}, sort_keys=True,
                      ensure_ascii=False, default=str)


def approval_of(n: NoticeAction, sid: str, workspace: str) -> str:
    import hashlib
    import hmac
    return hmac.new(_approval_key(), _covered(n, sid, workspace).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def is_approved(n: NoticeAction | None, sid: str, workspace: str) -> bool:
    import hmac
    return bool(n and n.approval and hmac.compare_digest(n.approval, approval_of(n, sid, workspace)))


# --- is the studio open? (a scheduled task hands its run to it) ----------------------------------
def studio_file() -> Path:
    return Path(os.getenv("AFS_STUDIO_FILE", Path.home() / ".agent-flow-studio" / "studio.json"))


def mark_studio(url: str | None) -> None:
    """The open studio's address (written when it starts, removed when it stops)."""
    f = studio_file()
    try:
        if url is None:
            f.unlink(missing_ok=True)
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
    except OSError:
        pass


HEADLESS_STALE = 120  # seconds: the lock of a headless run nobody touched since then is dead


def headless_file() -> Path:
    return studio_file().with_name("headless.lock")


def headless_running() -> bool:
    """A scheduled run goes now with the studio closed (scheduled.py keeps its lock fresh)."""
    try:
        return time.time() - headless_file().stat().st_mtime < HEADLESS_STALE
    except OSError:
        return False


def studio_url() -> str | None:
    try:
        url = json.loads(studio_file().read_text(encoding="utf-8")).get("url")
    except (OSError, ValueError, AttributeError):
        return None
    return url if isinstance(url, str) and re.match(r"^http://(127\.0\.0\.1|localhost):\d+/$", url) else None
