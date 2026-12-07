"""Schedules inside the running studio: on each tick of the queue clock, the times that came due
start their flow (or wait in the queue like any run); times that passed while the studio was
closed are never run by themselves: they wait for the person (Run now / Skip).
A mixin of `Runner` (editor/runner.py): it uses the runner's state through `self`."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ... import notify, workspaces
from ... import schedules as sch
from ...builder import FlowError, load_spec
from ...builder.compile import refuse_moved
from ...builder.types import check_value
from ...config import settings
from ...messages import MsgError, msg
from ...tools import io as io_tool
from .model import RunError

log = logging.getLogger(__name__)

# a time that came due less than this ago starts now; older ones passed while nothing checked
# (the studio was closed, the machine slept): they are "missed" and wait for the person
GRACE = 90
READ_TIMEOUT = 120  # seconds: a connector read that does not answer is an error (never a hang)
MATCH_TIMEOUT = 5  # seconds for a schedule's `match` pattern (it runs in a thread)
MATCH_TEXT = 20_000  # the pattern sees at most this much of the field
# the patterns run in their own two threads: one that never ends cannot take the threads other
# parts use (and the save check refuses the patterns that can run for ever)
_MATCH_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="schedule-match")
SYSTEM_GRACE = 15 * 60  # a Windows task that has not run 15 minutes after its time: missed
NOTICE_TIMEOUT = 60  # seconds for the pre-approved message of a schedule
TOLD_AGAIN = 3600  # the same desktop notice for a schedule at most once an hour
SKIP_WARN = 3  # skipped this many times in a row (the last run still going): say so
SAVE_EVERY = 60  # seconds: the last check goes to disk at most this often (when nothing else changed)
DISMISS = ("missed", "error", "ended")  # what the person can answer on a schedule's card


def _check_action(name: str, src: sch.InputSource) -> list[Any]:
    """A connector read for an input: the connector is here, the action exists, it only reads,
    and its fixed params fit (checked against this workspace's connectors)."""
    from ...connections import actions as conn_actions
    from ...connections import store
    conn = store.load().get(str(src.connector))
    if conn is None:
        return [msg("schedule.connector_unknown", "input {name}: no connector {connector} here",
                    name=name, connector=str(src.connector))]
    a = conn.actions.get(str(src.action))
    if a is None:
        return [msg("schedule.action_unknown", "input {name}: {connector} has no action {action}",
                    name=name, connector=str(src.connector), action=str(src.action))]
    if a.access != "read":
        return [msg("schedule.action_write", "input {name}: {action} writes; an input is only read "
                    "with a read action", name=name, action=str(src.action))]
    try:
        conn_actions.check_params(a, src.params)
    except (conn_actions.ActionError, ValueError) as e:
        return [msg("schedule.action_params", "input {name}: {reason}", name=name, reason=str(e))]
    return []


def mask(text: str) -> str:
    """Text from a site or a connector error, safe to keep and show: secret-like parts, emails
    and phone numbers masked."""
    from ...connections import actions as conn_actions
    from ...connections.model import _SECRET_LIKE
    return str(conn_actions.redact(_SECRET_LIKE.sub("[hidden]", text), ["email", "phone"]))


def _paths(result: Any, limit: int = 12) -> list[str]:
    """The field paths a result offers (top level and one level down), to pick from."""
    out: list[str] = []
    items = result.items() if isinstance(result, dict) else []
    for k, v in items:
        if isinstance(v, dict) and v:
            out += [f"{k}.{c}" for c in v]
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            out += [f"{k}[].{c}" for c in v[0]]
        else:
            out.append(str(k))
    return out[:limit]


async def try_read(src: sch.InputSource) -> dict[str, Any]:
    """One connector read, explained: {ok, value} or {ok: False, reason: failed | no_value |
    no_match, error, paths (what the result offers), text (the field before `match`)}."""
    from ...connections import actions as conn_actions
    from ...connections.web import pick
    where = {"connector": src.connector, "action": src.action, "field": src.field}
    try:
        r = await asyncio.wait_for(conn_actions.run(str(src.connector), str(src.action),
                                                    dict(src.params)), READ_TIMEOUT)
    except asyncio.TimeoutError:  # not the built-in TimeoutError on Python 3.10
        return where | {"ok": False, "reason": "failed",
                        "error": f"no answer in {READ_TIMEOUT} seconds"}
    except Exception as e:  # noqa: BLE001 — told to the person, masked (it may hold page text)
        return where | {"ok": False, "reason": "failed", "error": mask(str(e))[:300]}
    result = r.get("values") if "values" in r else r.get("body")
    raw = pick(result, str(src.field)) if isinstance(result, dict | list) else None
    if raw is None or raw == "" or raw == []:
        return where | {"ok": False, "reason": "no_value", "paths": _paths(result)}
    if src.match:  # off the loop, with a time limit: a person's pattern on a site's text
        try:
            found = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(
                _MATCH_POOL, re.search, src.match, str(raw)[:MATCH_TEXT]), MATCH_TIMEOUT)
        except asyncio.TimeoutError:  # not the built-in TimeoutError on Python 3.10
            return where | {"ok": False, "reason": "failed", "error": "the pattern took too long"}
        if not found:
            return where | {"ok": False, "reason": "no_match", "text": mask(str(raw))[:200]}
        raw = found.group(1) if found.groups() else found.group(0)
    return where | {"ok": True, "value": raw}


async def read_source(name: str, src: sch.InputSource) -> Any:
    """One input read with a connector's read action: `field` from its result, then `match`."""
    r = await try_read(src)
    if r["ok"]:
        return r["value"]
    act = f"{src.connector} · {src.action}"
    raise RunError(422, {
        "failed": f"input {name}: {act} failed: {r.get('error')}",
        "no_value": f"input {name}: no value at {src.field} in the result of {act}",
        "no_match": f"input {name}: the field has \"{r.get('text')}\", but the pattern found nothing",
    }[r["reason"]])


def _check_notice(n: sch.NoticeAction) -> list[Any]:
    """The message's connector is here, its action exists, and the texts fill its parameters."""
    from ...connections import store
    conn = store.load().get(n.connector)
    if conn is None:
        return [msg("schedule.notice_connector", "message: no connector {connector} here",
                    connector=n.connector)]
    a = conn.actions.get(n.action)
    if a is None:
        return [msg("schedule.notice_action", "message: {connector} has no action {action}",
                    connector=n.connector, action=n.action)]
    unknown = set(n.params) - set(a.params)
    lacking = [p for p, d in a.params.items() if d.required and not n.params.get(p)]
    if unknown or lacking:
        return [msg("schedule.notice_params", "message: unknown {unknown}; missing {lacking}",
                    unknown=", ".join(sorted(unknown)) or "-", lacking=", ".join(lacking) or "-")]
    return []


def _fill(text: str, values: dict[str, str]) -> str:
    """{name} parts of a notice text (only the known names; nothing else is read)."""
    return re.sub(r"\{(flow|title|status|run|when|link)\}", lambda m: values[m.group(1)], text)


def _audit_read(schedule: str, connector: str, action: str, params: list[str],
                tool: str = "schedule_input") -> None:
    """A schedule's connector read in runs/audit.jsonl, like an action node (names only)."""
    try:
        settings.runs_dir.mkdir(parents=True, exist_ok=True)
        with (settings.runs_dir / "audit.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "tool": tool, "agent": f"schedule:{schedule}",
                                "input": {"connection": connector, "action": action, "params": params}},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


class ScheduleMixin:

    # --- the clock
    def tick_schedules(self) -> None:
        """Every workspace's schedules: due times start (or queue), older ones become missed.
        A broken schedule or workspace never stops the others."""
        now = self.clock()
        for ws in self._all_spaces():
            try:
                self._tick_space(ws, now)
            except Exception:  # logged; the next workspace still ticks
                log.exception("schedules of workspace %s", ws.name)

    def _tick_space(self, ws: Any, now: float) -> None:
        items = sch.load_all(ws.name)
        if not items:
            return
        mem: dict[str, float] = self._sched_checked
        with workspaces.using(ws):
            root = workspaces.scoped(settings.runs_dir)
            state = sch.load_state(root)
            dirty = False
            for sid, s in items.items():
                st = state.setdefault(sid, {})
                if s.mode == "system":  # the Windows task starts it; here only what it missed
                    dirty |= self._tick_system(ws, s, st, now)
                    continue
                key = f"{ws.name}/{sid}"
                checked = mem.get(key, st.get("checked"))
                mem[key] = now
                if now - float(st.get("checked") or 0) >= SAVE_EVERY:
                    st["checked"] = now  # on disk now and then: after a restart, missed times count
                    dirty = True
                if checked is None or not s.enabled:  # a new (or paused) schedule counts from now on
                    if st.get("checked") is None:
                        st["checked"] = now
                        dirty = True
                    continue
                try:
                    dirty |= self._tick_one(ws, s, st, float(checked), now)
                except Exception as e:  # the schedule says it did not start
                    log.exception("schedule %s", sid)
                    st["last"] = {"ts": now, "due": now, "how": "schedule", "outcome": "error",
                                  "message": str(e)[:300]}
                    st.pop("error_seen", None)
                    dirty = True
            if dirty:
                for k, v in state.items():
                    if k in items and f"{ws.name}/{k}" in mem:
                        v["checked"] = mem[f"{ws.name}/{k}"]
                sch.save_state(root, {k: v for k, v in state.items() if k in items})

    def _tick_system(self, ws: Any, s: sch.Schedule, st: dict[str, Any], now: float) -> bool:
        """A schedule run with the studio closed: the task (scheduled.py) records `checked` each
        time it runs; a time that is more than SYSTEM_GRACE old and after that was missed
        (the computer was off or asleep). The studio never starts it itself."""
        checked = st.get("checked")
        end = now - SYSTEM_GRACE
        if checked is None or not s.enabled:
            if checked is None:
                st["checked"] = now
                return True
            return False
        if end <= float(checked):
            return False
        n, first, last = sch.due_between(s.when, float(checked), end, s.anchor)
        st["checked"] = end
        if n and last is not None and not self._moved_flow(s):  # moved: an attention item
            m = st.get("missed") or {}
            st["missed"] = {"count": int(m.get("count") or 0) + n, "first": m.get("first") or first,
                            "last": last}
            self._tell_desktop(ws, s, "missed", str(st["missed"]["count"]))
        return True

    def _tick_one(self, ws: Any, s: sch.Schedule, st: dict[str, Any], checked: float,
                  now: float) -> bool:
        n, first, last = sch.due_between(s.when, checked, now, s.anchor)
        if not n or last is None:
            return False
        if self._moved_flow(s):  # moved to Claude Code: it stops (schedule_attention says so)
            return False
        late = n - 1 if now - last <= GRACE else n  # only the newest one may start
        if late:
            m = st.get("missed") or {}
            before = last if late == n else sch.due_between(s.when, checked, last - 1, s.anchor)[2]
            st["missed"] = {"count": int(m.get("count") or 0) + late,
                            "first": m.get("first") or first, "last": before}
            self._tell_desktop(ws, s, "missed", str(st["missed"]["count"]))
        if now - last <= GRACE:
            if self._needs_read(s) and not self._schedule_busy(s.id, ws.name):
                self._fire_later(ws, s, last, "schedule")  # reads its inputs first (async)
                st["last"] = {"ts": now, "due": last, "how": "schedule", "outcome": "reading"}
                return True
            st["last"] = self._fire(ws, s, last, "schedule")
            if st["last"]["outcome"] == "error":
                self._tell_desktop(ws, s, "error", st["last"].get("message") or "")
            st["skips"] = int(st.get("skips") or 0) + 1 if st["last"]["outcome"] == "skipped" else 0
            st.pop("error_seen", None)
        return True

    # --- one start
    def _fire(self, ws: Any, s: sch.Schedule, due: float, how: str,
              read: dict[str, Any] | None = None) -> dict[str, Any]:
        """Starts the schedule's flow for the time `due` (now if nothing runs, else in the queue);
        never a second run while the last one still goes or waits in the queue. `read`: the
        values already read with connector actions (`_read_inputs`)."""
        out: dict[str, Any] = {"ts": self.clock(), "due": due, "how": how}
        with workspaces.using(ws, s.env):
            if self._schedule_busy(s.id, ws.name, reading_ok=read is not None):
                return out | {"outcome": "skipped", "message": "the last run still goes"}
            try:
                spec, _ = load_spec(s.flow, base=self.flows_base())
                refuse_moved(spec)
                if sch.uses_auto(spec):
                    raise RunError(422, "the flow writes without asking (autonomy auto): "
                                        "a schedule never starts it")
                if s.env and s.env not in ws.env_names():
                    raise RunError(422, f"the environment {s.env} is not in this workspace")
                inputs, handoff = self._schedule_inputs(s)
                inputs.update(read or {})
                kw: dict[str, Any] = {"mode": "full", "run_id": self._free_run_id(s, due),
                                      "inputs": inputs, "handoff": handoff,
                                      "schedule": {"id": s.id, "due": due, "how": how}}
                if self.holds():
                    item = self.enqueue(s.flow, **kw)
                    return out | {"outcome": "queued", "queued": item["id"], "input": kw["run_id"]}
                run = self.start(s.flow, None, **kw)
                return out | {"outcome": "started", "run": run.id, "input": run.input}
            except Exception as e:  # whatever it was, the schedule records it
                detail = getattr(e, "detail", None)
                text = detail if isinstance(detail, str) else str(e)
                if isinstance(detail, dict):
                    text = "; ".join(f"{k}: {v}" for k, v in detail.items())
                if not isinstance(e, (RunError, FlowError, MsgError, ValueError, OSError)):
                    log.exception("schedule %s", s.id)
                return out | {"outcome": "error", "message": text[:300]}

    def _moved_flow(self, s: sch.Schedule) -> str | None:
        """Where the schedule's flow moved to (Claude Code), or None (also when it does not
        load: the start says why)."""
        try:
            return load_spec(s.flow, base=self.flows_base())[0].moved_to
        except (FlowError, OSError):
            return None

    def _free_run_id(self, s: sch.Schedule, due: float) -> str:
        """The run id for this time, with -2, -3… when that one is taken (Run now twice in a
        minute, or two schedules of one long-named flow)."""
        base = sch.run_id(s.flow, s.id, due)
        names = {str(i.get("name")) for i in self.queued}
        rid, k = base, 1
        while rid in names or io_tool.run_dir(rid).exists():
            k += 1
            rid = f"{base[:40 - len(str(k)) - 1]}-{k}"
        return rid

    def _needs_read(self, s: sch.Schedule) -> bool:
        return any(src.kind() == "action" for src in s.inputs.values())

    def _fire_later(self, ws: Any, s: sch.Schedule, due: float, how: str) -> None:
        """A schedule with inputs read by a connector: the actions run in a task (the clock never
        waits for a site), then the flow starts as usual and the state says how it went."""
        key = f"{ws.name}/{s.id}"
        self._sched_reading.add(key)

        async def go() -> None:
            try:
                last = await self._fire_async(ws, s, due, how)
            finally:
                self._sched_reading.discard(key)
            with workspaces.using(ws):
                root = workspaces.scoped(settings.runs_dir)
                state = sch.load_state(root)
                st = state.setdefault(s.id, {})
                st["last"] = last
                st["skips"] = int(st.get("skips") or 0) + 1 if last["outcome"] == "skipped" else 0
                st.pop("error_seen", None)
                sch.save_state(root, state)
            if last["outcome"] == "error":
                self._tell_desktop(ws, s, "error", last.get("message") or "")
        # the queue clock calls tick() on the server's event loop (tests run it in asyncio.run)
        task = asyncio.get_running_loop().create_task(go())
        self._sched_tasks.add(task)
        task.add_done_callback(self._sched_tasks.discard)

    async def _fire_async(self, ws: Any, s: sch.Schedule, due: float, how: str) -> dict[str, Any]:
        """Reads the inputs that come from connector actions, then starts (or queues) the run."""
        try:
            with workspaces.using(ws, s.env):
                read = await self._read_inputs(s)
        except Exception as e:  # the start did not happen: the schedule says why
            if not isinstance(e, (RunError, ValueError, OSError)):
                log.exception("schedule %s", s.id)
            return {"ts": self.clock(), "due": due, "how": how, "outcome": "error",
                    "message": mask(str(getattr(e, "detail", None) or e))[:300]}
        return self._fire(ws, s, due, how, read=read)

    async def _read_inputs(self, s: sch.Schedule) -> dict[str, Any]:
        """Each input read with a connector's read action: the action runs (audited with names
        only, never the values), `field` takes the value from its result, `match` its part."""
        out: dict[str, Any] = {}
        for name, src in s.inputs.items():
            if src.kind() == "action":
                _audit_read(s.id, str(src.connector), str(src.action), list(src.params))
                out[name] = await read_source(name, src)
        return out

    def _schedule_busy(self, sid: str, ws: str, reading_ok: bool = False) -> bool:
        if not reading_ok and f"{ws}/{sid}" in self._sched_reading:
            return True  # its inputs are being read: the run is on its way
        for r in self.runs.values():
            sched = (r.events[0].get("schedule") if r.events else None) or {}
            if sched.get("id") == sid and (r.workspace or workspaces.STUDIO) == ws \
                    and r.status in ("running", "decided"):
                return True
        return any(i["workspace"] == ws and (i["_kw"].get("schedule") or {}).get("id") == sid
                   for i in self.queued)

    def _schedule_inputs(self, s: sch.Schedule) -> tuple[dict[str, Any], dict[str, Any]]:
        """The values of a scheduled run: fixed ones, and outputs of the last finished run of
        another flow (with the hand-off that says where each came from)."""
        inputs: dict[str, Any] = {}
        handoff: dict[str, Any] = {}
        for name, src in s.inputs.items():
            if src.flow is None:
                inputs[name] = src.value
                continue
            agent, output = (src.output or ".").split(".", 1)
            past = next((r for r in self.past_runs(src.flow, limit=100)
                         if r["status"] == "done"), None)
            if past is None:
                raise RunError(422, f"input {name}: the flow {src.flow} has no finished run yet")
            inputs[name] = self.output_value(src.flow, past["input"], agent, output)
            handoff[name] = {"flow": src.flow, "run": past["input"], "agent": agent,
                             "output": output}
        return inputs, handoff

    # --- a scheduled run ended (called by the runner's `end` event)
    def _schedule_ended(self, run: Any, ev: dict[str, Any]) -> None:
        """Keeps the end of a scheduled run for the person, as its schedule's `notice` says:
        `always`, or `problems` when it did not end well. It stays until seen or dismissed."""
        sched = (run.events[0].get("schedule") if run.events else None) or {}
        ws = workspaces.get_or_none(run.workspace or workspaces.STUDIO) or workspaces.STUDIO_WS
        s = sch.load_all(ws.name).get(sched.get("id") or "")
        status = str(ev.get("status") or "")
        if s is None or status in ("paused", "decided", "stopped"):
            return  # a stop was the person's own act
        n = s.notice_action
        if n and status != "gate" and (n.on == "always" or status != "done"):
            self._send_notice(ws, s, run, status)
        if s.notice == "never" or status == "gate" or (s.notice == "problems" and status == "done"):
            return  # a wait at a gate shows as one already
        with workspaces.using(ws):
            root = workspaces.scoped(settings.runs_dir)
            state = sch.load_state(root)
            self._tell_desktop(ws, s, "ended", status)
            state.setdefault(s.id, {})["ended"] = {
                "id": run.id, "input": run.input, "status": status, "ended": ev.get("ts"),
                "message": str(ev.get("message") or "")[:200] or None}
            sch.save_state(root, state)

    def _send_notice(self, ws: Any, s: sch.Schedule, run: Any, status: str) -> None:
        """The schedule's pre-approved message (a task: the run's end never waits for it). Only
        sent when the approval still matches (the connector, the action, the texts); audited
        with names only; a failure shows on the schedule."""
        n = s.notice_action
        assert n is not None
        from datetime import datetime

        from ...connections import actions as conn_actions
        base = sch.studio_url() or "http://127.0.0.1:8765/"
        values = {"flow": s.flow, "title": s.title or s.flow, "status": status, "run": run.input,
                  "when": datetime.now().strftime("%Y-%m-%d %H:%M"),
                  "link": f"{base}#flow={s.flow}&run={run.input}"}

        async def go() -> None:
            error = None
            if not sch.is_approved(n, s.id, ws.name):
                error = "the message is not approved (it changed since): open the schedule to approve it"
            else:
                params = {k: _fill(v, values) for k, v in n.params.items()}
                _audit_read(s.id, n.connector, n.action, list(params), tool="schedule_notice")
                try:
                    await asyncio.wait_for(conn_actions.run(n.connector, n.action, params), NOTICE_TIMEOUT)
                except asyncio.TimeoutError:  # not the built-in TimeoutError on Python 3.10
                    error = f"no answer in {NOTICE_TIMEOUT} seconds"
                except Exception as e:  # noqa: BLE001 — the run is done; the message says why
                    error = mask(str(e))[:300]
            with workspaces.using(ws):
                root = workspaces.scoped(settings.runs_dir)
                state = sch.load_state(root)
                st = state.setdefault(s.id, {})
                st["notice"] = {"ts": time.time(), "ok": error is None, "error": error}
                sch.save_state(root, state)
        task = asyncio.get_running_loop().create_task(go())
        self._sched_tasks.add(task)
        task.add_done_callback(self._sched_tasks.discard)

    def _tell_desktop(self, ws: Any, s: sch.Schedule, kind: str, detail: str) -> None:
        """A desktop notification, when the schedule asks for one (English: the server has no
        UI language; the studio's own cards say it in the person's language)."""
        if not s.desktop or s.notice == "never" or (kind == "ended" and s.notice == "problems"
                                                    and detail == "done"):
            return
        key, now = f"{ws.name}/{s.id}/{kind}", time.time()
        if now - self._sched_told.get(key, 0) < TOLD_AGAIN and kind != "ended":
            return  # a schedule that fails every 5 minutes says it once an hour, not each time
        self._sched_told[key] = now
        name = s.title or s.flow
        kind = "done" if kind == "ended" and detail == "done" else "bad" if kind == "ended" else kind
        text = notify.TEXTS.get(s.lang, notify.TEXTS["en"])[kind].format(n=detail)
        base = sch.studio_url() or "http://127.0.0.1:8765/"
        notify.desktop(f"Agent Flow Studio · {name}", text, link=f"{base}#flow={s.flow}")

    # --- the person
    def check_schedule(self, s: sch.Schedule) -> None:
        """What a schedule needs before it is saved (MsgError with every problem): the flow
        exists here and is not auto, the environment is the workspace's; each input is one of
        the flow's, is not a file, and a fixed value fits its type; every required input has a
        source."""
        try:
            spec, _ = load_spec(s.flow, base=self.flows_base())
        except FlowError as e:
            raise MsgError(msg("schedule.flow_unknown", "flow {flow}: not found here or broken",
                               flow=s.flow)) from e
        errors = []
        if sch.uses_auto(spec):
            errors.append(msg("schedule.auto_flow", "this flow writes without asking (autonomy: "
                              "autonomous). A scheduled run must ask before it writes: choose "
                              "another autonomy in Flow properties"))
        if s.mode == "system":
            from ... import system_tasks
            try:
                system_tasks.triggers(s.when, s.anchor)
                system_tasks.task_name(workspaces.current().name, s.id or "new")
            except MsgError as e:
                errors += e.msgs
        if s.notice_action:
            errors += _check_notice(s.notice_action)
        if s.env and s.env not in workspaces.current().env_names():
            errors.append(msg("schedule.env_unknown", "environment {env}: not in this workspace",
                              env=s.env))
        declared = spec.flow_inputs() if spec.inputs else {}
        for name, src in s.inputs.items():
            t = declared.get(name)
            if t is None:
                errors.append(msg("schedule.input_unknown", "input {name}: not an input of the flow",
                                  name=name))
            elif t.type == "file":
                errors.append(msg("schedule.input_file", "input {name}: files cannot be scheduled "
                                  "yet", name=name))
            elif src.kind() == "action":
                errors += _check_action(name, src)
            elif src.flow is None:
                try:
                    check_value(t, src.value)
                except ValueError as e:
                    errors.append(msg("schedule.input_type", "input {name}: {reason}", name=name,
                                      reason=str(e)))
        for name, t in declared.items():
            if t.required and t.default is None and not t.show_if and name not in s.inputs:
                errors.append(msg("schedule.input_missing", "input {name}: required, give it a "
                                  "value or a run to take it from", name=name))
        if errors:
            raise MsgError(*errors)

    async def run_schedule_now(self, sid: str, how: str = "now") -> dict[str, Any]:
        """Run once now (the person's button): also answers its missed times and its error.
        Inputs read with a connector are read first (the person waits for them)."""
        s = sch.load_all(workspaces.current().name).get(sid)
        if s is None:
            raise RunError(404, "that schedule does not exist")
        root = workspaces.scoped(settings.runs_dir)
        ws = workspaces.current()
        if self._schedule_busy(s.id, ws.name):
            raise RunError(409, "the last run of this schedule still goes")
        last = await self._fire_async(ws, s, self.clock(), how)
        state = sch.load_state(root)  # read after the start: nothing in between is lost
        st = state.setdefault(sid, {})
        st["last"] = last
        if how == "system":  # the Windows task: its time is checked; the person's cards stay
            st["checked"] = self.clock()
        elif last["outcome"] in ("started", "queued"):
            for k in ("missed", "error_seen"):
                st.pop(k, None)
            st["skips"] = 0
        sch.save_state(root, state)
        if last["outcome"] == "error":
            raise RunError(422, last["message"])
        if last["outcome"] == "skipped":
            raise RunError(409, "the last run of this schedule still goes")
        return last

    def dismiss_schedule(self, sid: str, what: str) -> None:
        """The person answered a card: skip the missed times, or hide an error or an end."""
        root = workspaces.scoped(settings.runs_dir)
        state = sch.load_state(root)
        st = state.get(sid)
        if st is None:
            return
        if what == "missed":
            st.pop("missed", None)
            st["skips"] = 0
        elif what == "error":
            st["error_seen"] = True
            if st.get("notice"):
                st["notice"]["seen"] = True
        elif what == "ended":
            st.pop("ended", None)
        sch.save_state(root, state)

    def skip_missed(self, sid: str) -> None:
        self.dismiss_schedule(sid, "missed")

    def _task_status(self, s: sch.Schedule) -> str:
        """The Windows task of a schedule (asked at most once a minute: it starts a process)."""
        from ... import system_tasks
        key, now = f"{workspaces.current().name}/{s.id}", time.time()
        hit = self._task_seen.get(key)
        if hit and now - hit[0] < 60 and hit[2] == s.when:
            return hit[1]
        status = system_tasks.status(s, workspaces.current().name)
        self._task_seen[key] = (now, status, s.when)
        return status

    def schedule_state(self) -> dict[str, Any]:
        """The machine state of this workspace's schedules (last, missed, skips), by id."""
        return sch.load_state(workspaces.scoped(settings.runs_dir))

    def schedule_attention(self) -> dict[str, Any]:
        """What the schedules of this workspace ask of the person: missed times (Run once now /
        Skip), a start that failed, schedules that keep skipping, and scheduled runs that ended
        (as the schedule's notice says; kept until seen or dismissed)."""
        items = sch.load_all(workspaces.current().name)
        state = self.schedule_state()
        out: dict[str, list[dict[str, Any]]] = {"missed": [], "errors": [], "skipping": [],
                                                 "ended": []}
        titles: dict[str, str] = {}
        moved: dict[str, str | None] = {}

        def title(flow: str) -> str:  # the flow's own title (the card names it, not its id)
            if flow not in titles:
                try:
                    spec = load_spec(flow, base=self.flows_base())[0]
                    titles[flow], moved[flow] = spec.title or flow, spec.moved_to
                except FlowError:
                    titles[flow], moved[flow] = flow, None
            return titles[flow]
        for sid, s in items.items():
            st = state.get(sid) or {}
            base = {"schedule": sid, "flow": s.flow, "title": title(s.flow)}
            if s.title:
                base["title"] = s.title
            last = st.get("last") or {}
            if moved.get(s.flow) and s.enabled:  # stays until the schedule is paused or deleted
                out["errors"].append(base | {"kind": "moved", "path": moved[s.flow],
                                             "message": f"the flow was moved to Claude Code "
                                                        f"({moved[s.flow]}): this schedule "
                                                        f"stopped; pause or delete it"})
                continue
            if st.get("missed") and s.enabled:
                out["missed"].append(base | st["missed"])
            if last.get("outcome") == "error" and not st.get("error_seen"):
                out["errors"].append(base | {"message": last.get("message"), "ts": last.get("ts")})
            if int(st.get("skips") or 0) >= SKIP_WARN:
                out["skipping"].append(base | {"skips": st["skips"], "since": last.get("ts")})
            if st.get("ended"):
                out["ended"].append(base | st["ended"])
            if s.mode == "system" and s.enabled and self._task_status(s) in ("missing", "changed"):
                out["errors"].append(base | {"kind": "task", "message": self._task_status(s)})
            notice = st.get("notice") or {}
            if notice and not notice.get("ok") and not notice.get("seen"):
                out["errors"].append(base | {"kind": "notice", "message": notice.get("error"),
                                             "ts": notice.get("ts")})
        return out
