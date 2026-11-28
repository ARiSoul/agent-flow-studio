"""Schedules inside the running studio: on each tick of the queue clock, the times that came due
start their flow (or wait in the queue like any run); times that passed while the studio was
closed are never run by themselves: they wait for the person (Run now / Skip).
A mixin of `Runner` (editor/runner.py): it uses the runner's state through `self`."""
from __future__ import annotations

import logging
from typing import Any

from ... import schedules as sch
from ... import workspaces
from ...builder import FlowError, load_spec
from ...builder.types import check_value
from ...config import settings
from ...messages import MsgError, msg
from ...tools import io as io_tool
from .model import RunError

log = logging.getLogger(__name__)

# a time that came due less than this ago starts now; older ones passed while nothing checked
# (the studio was closed, the machine slept): they are "missed" and wait for the person
GRACE = 90
SKIP_WARN = 3  # skipped this many times in a row (the last run still going): say so
SAVE_EVERY = 60  # seconds: the last check goes to disk at most this often (when nothing else changed)
DISMISS = ("missed", "error", "ended")  # what the person can answer on a schedule's card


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

    def _tick_one(self, ws: Any, s: sch.Schedule, st: dict[str, Any], checked: float,
                  now: float) -> bool:
        n, first, last = sch.due_between(s.when, checked, now, s.anchor)
        if not n or last is None:
            return False
        late = n - 1 if now - last <= GRACE else n  # only the newest one may start
        if late:
            m = st.get("missed") or {}
            before = last if late == n else sch.due_between(s.when, checked, last - 1, s.anchor)[2]
            st["missed"] = {"count": int(m.get("count") or 0) + late,
                            "first": m.get("first") or first, "last": before}
        if now - last <= GRACE:
            st["last"] = self._fire(ws, s, last, "schedule")
            st["skips"] = int(st.get("skips") or 0) + 1 if st["last"]["outcome"] == "skipped" else 0
            st.pop("error_seen", None)
        return True

    # --- one start
    def _fire(self, ws: Any, s: sch.Schedule, due: float, how: str) -> dict[str, Any]:
        """Starts the schedule's flow for the time `due` (now if nothing runs, else in the queue);
        never a second run while the last one still goes or waits in the queue."""
        out: dict[str, Any] = {"ts": self.clock(), "due": due, "how": how}
        with workspaces.using(ws, s.env):
            if self._schedule_busy(s.id, ws.name):
                return out | {"outcome": "skipped", "message": "the last run still goes"}
            try:
                spec, _ = load_spec(s.flow, base=self.flows_base())
                if sch.uses_auto(spec):
                    raise RunError(422, "the flow writes without asking (autonomy auto): "
                                        "a schedule never starts it")
                if s.env and s.env not in ws.env_names():
                    raise RunError(422, f"the environment {s.env} is not in this workspace")
                inputs, handoff = self._schedule_inputs(s)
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

    def _schedule_busy(self, sid: str, ws: str) -> bool:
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
        if s is None or s.notice == "never" or status in ("gate", "paused", "decided", "stopped"):
            return  # a wait shows as one already; a stop was the person's own act
        if s.notice == "problems" and status == "done":
            return
        with workspaces.using(ws):
            root = workspaces.scoped(settings.runs_dir)
            state = sch.load_state(root)
            state.setdefault(s.id, {})["ended"] = {
                "id": run.id, "input": run.input, "status": status, "ended": ev.get("ts"),
                "message": str(ev.get("message") or "")[:200] or None}
            sch.save_state(root, state)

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

    def run_schedule_now(self, sid: str) -> dict[str, Any]:
        """Run once now (the person's button): also answers its missed times and its error."""
        s = sch.load_all(workspaces.current().name).get(sid)
        if s is None:
            raise RunError(404, "that schedule does not exist")
        root = workspaces.scoped(settings.runs_dir)
        last = self._fire(workspaces.current(), s, self.clock(), "now")
        state = sch.load_state(root)  # read after the start: nothing in between is lost
        st = state.setdefault(sid, {})
        st["last"] = last
        if last["outcome"] in ("started", "queued"):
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
        elif what == "ended":
            st.pop("ended", None)
        sch.save_state(root, state)

    def skip_missed(self, sid: str) -> None:
        self.dismiss_schedule(sid, "missed")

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

        def title(flow: str) -> str:  # the flow's own title (the card names it, not its id)
            if flow not in titles:
                try:
                    titles[flow] = load_spec(flow, base=self.flows_base())[0].title or flow
                except FlowError:
                    titles[flow] = flow
            return titles[flow]
        for sid, s in items.items():
            st = state.get(sid) or {}
            base = {"schedule": sid, "flow": s.flow, "title": s.title or title(s.flow)}
            last = st.get("last") or {}
            if st.get("missed") and s.enabled:
                out["missed"].append(base | st["missed"])
            if last.get("outcome") == "error" and not st.get("error_seen"):
                out["errors"].append(base | {"message": last.get("message"), "ts": last.get("ts")})
            if int(st.get("skips") or 0) >= SKIP_WARN:
                out["skipping"].append(base | {"skips": st["skips"], "since": last.get("ts")})
            if st.get("ended"):
                out["ended"].append(base | st["ended"])
        return out
