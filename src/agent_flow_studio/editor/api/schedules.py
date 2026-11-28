"""Schedules (schedules.py): list, save, delete, the next times, Run now, missed times."""
from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import ValidationError

from ... import notify, system_tasks, workspaces
from ... import schedules as sch
from ...messages import MsgError, msg, to_json
from ..runner import RunError
from ..runs.scheduling import DISMISS, _audit_read, _check_action, try_read
from .common import Ctx


def _problems(e: Exception) -> HTTPException:
    """422 with every problem: {msg, code, params} (the editor shows them in the UI language)."""
    msgs: list[Any] = []
    if isinstance(e, ValidationError):
        for x in e.errors():
            inner = (x.get("ctx") or {}).get("error")
            if isinstance(inner, MsgError):
                msgs += inner.msgs
            else:
                where = ".".join(str(p) for p in x["loc"])
                msgs.append(f"{where}: {x['msg']}" if where else x["msg"])
    elif isinstance(e, MsgError):
        msgs = list(e.msgs)
    else:
        msgs = [str(e)]
    return HTTPException(422, {"problems": [{"msg": str(m), **(to_json(m) or {})} for m in msgs]})


def register(app: FastAPI, ctx: Ctx) -> None:
    """The routes that change schedules or their state are `async`: they run on the event loop,
    like the queue clock, so they never interleave with a tick (and a start can spawn its task)."""
    csrf, runner = ctx.csrf, ctx.runner

    def _here() -> str:
        return workspaces.current().name

    def _detail(s: sch.Schedule, state: dict[str, Any]) -> dict[str, Any]:
        st = state.get(s.id) or {}
        now = runner.clock()
        out = s.dump() | {
            "next": sch.next_after(s.when, now, s.anchor) if s.enabled else None,
            "last": st.get("last"), "missed_times": st.get("missed"), "skips": int(st.get("skips") or 0),
            "notice_sent": st.get("notice")}
        if s.notice_action:  # the approval stays on the server: the page only learns whether it holds
            out["notice_action"].pop("approval", None)
            out["notice_approved"] = sch.is_approved(s.notice_action, s.id, _here())
        if s.mode == "system":
            out["system"] = runner._task_status(s) if s.enabled else "paused"
            out["system_task"] = system_tasks.task_name(_here(), s.id)
        return out

    @app.get("/api/schedules")
    def schedules_list(flow: str = "") -> dict[str, Any]:
        """The schedules of this workspace (or of one flow), with next and last times."""
        state = runner.schedule_state()
        items = [_detail(s, state) for s in sch.load_all(_here()).values()
                 if not flow or s.flow == flow]
        ws = workspaces.current()
        envs = [{"name": n, "kind": e.kind} for n, e in (ws.spec.environments.items() if ws.spec else [])]
        return {"schedules": sorted(items, key=lambda x: (x["next"] is None, x["next"] or 0)),
                "file": str(sch.schedules_file(_here())), "environments": envs,
                "broken": [{"id": k, "error": v} for k, v in sch.broken(_here()).items()],
                "default_env": workspaces.current_env(), "workspace": _here(),
                "system_folder": system_tasks.command(_here(), "x")[2]}

    def _parse(body: dict[str, Any], sid: str) -> sch.Schedule:
        data = {k: v for k, v in body.items() if k not in (
            "next", "last", "missed_times", "skips", "system", "system_task", "notice_approved",
            "notice_sent", "register", "approve_notice", "create")}
        if isinstance(data.get("notice_action"), dict):
            data["notice_action"] = {k: v for k, v in data["notice_action"].items() if k != "approval"}
        try:
            s = sch.Schedule.model_validate(data | {"id": sid})
            runner.check_schedule(s)
        except (ValidationError, MsgError) as e:
            raise _problems(e) from e
        return s

    @app.post("/api/schedules/preview", dependencies=[Depends(csrf)])
    def schedule_preview(body: dict[str, Any]) -> dict[str, Any]:
        """The next 5 times of a `when` (nothing saved)."""
        try:
            when = sch.When.model_validate(body.get("when") or {})
        except (ValidationError, MsgError) as e:
            raise _problems(e) from e
        now = runner.clock()
        anchor = float(body.get("anchor") or now)
        return {"times": sch.describe_next(when, now, anchor), "now": now}

    @app.put("/api/schedules/{sid}", dependencies=[Depends(csrf)])
    async def schedule_save(sid: str, body: dict[str, Any]) -> dict[str, Any]:
        """Saves a schedule (`new` as the id: a new one, its id from the flow)."""
        items = sch.load_all(_here())
        taken = set(items) | set(sch.broken(_here()))
        if sid == "new":
            sid = sch.new_id(taken)
        elif sid not in items and (body.get("create") is not True or sid in taken
                                   or not sch.ID.fullmatch(sid)):  # a new one takes the reviewed id
            raise HTTPException(404, "that schedule does not exist")
        old = items.get(sid)
        s = _parse(body, sid)
        if old is None or old.when != s.when:
            s = s.model_copy(update={"anchor": runner.clock()})  # "every N" counts from the change
        elif old is not None:
            s = s.model_copy(update={"anchor": old.anchor})
        if s.notice_action:  # approved by the person's click, or kept while nothing changed
            n = s.notice_action
            keep = old and old.notice_action and old.notice_action.canon() == n.canon() \
                and sch.is_approved(old.notice_action, sid, _here())
            approval = sch.approval_of(n, sid, _here()) if body.get("approve_notice") is True else (
                old.notice_action.approval if keep and old and old.notice_action else None)
            s = s.model_copy(update={"notice_action": n.model_copy(update={"approval": approval})})
        items[sid] = s
        sch.save_all(_here(), items)
        out = _detail(s, runner.schedule_state())
        try:  # the Windows task: created or updated only on the person's confirmed click
            if s.mode == "system" and s.enabled and body.get("register") is True:
                system_tasks.register(s, _here())
                runner._task_seen.pop(f"{_here()}/{sid}", None)
                out["system"] = runner._task_status(s)
            elif old is not None and old.mode == "system" and (s.mode != "system" or not s.enabled):
                system_tasks.unregister(_here(), sid)  # back to the studio, or paused: no task
                runner._task_seen.pop(f"{_here()}/{sid}", None)
                if s.mode == "system":
                    out["system"] = "paused"
        except MsgError as e:
            out["system_error"] = {"msg": str(e.msgs[0]), **(to_json(e.msgs[0]) or {})}
        return out

    @app.delete("/api/schedules/{sid}", dependencies=[Depends(csrf)])
    async def schedule_delete(sid: str) -> dict[str, Any]:
        items = sch.load_all(_here())
        old = items.pop(sid, None)
        if old is None and sid not in sch.broken(_here()):
            raise HTTPException(404, "that schedule does not exist")
        if old is not None and old.mode == "system":
            try:
                system_tasks.unregister(_here(), sid)
            except MsgError as e:
                raise _problems(e) from e
        sch.save_all(_here(), items, drop={sid})
        runner.skip_missed(sid)
        return {"ok": True}

    @app.post("/api/schedules/{sid}/run-now", dependencies=[Depends(csrf)])
    async def schedule_run_now(sid: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """Starts the schedule's run now (or queues it): also answers its missed times. A
        Windows task hands its run here with `how: system` when the studio is open."""
        how = "system" if (body or {}).get("how") == "system" else "now"
        try:
            return await runner.run_schedule_now(sid, how)
        except RunError as e:
            raise HTTPException(e.status, e.detail) from e

    @app.post("/api/schedules/{sid}/skip-missed", dependencies=[Depends(csrf)])
    async def schedule_skip_missed(sid: str) -> dict[str, Any]:
        runner.skip_missed(sid)
        return {"ok": True}

    @app.post("/api/schedules/{sid}/dismiss", dependencies=[Depends(csrf)])
    async def schedule_dismiss(sid: str, body: dict[str, Any]) -> dict[str, Any]:
        """The person answered a card: `what` = missed (skip them), error or ended (seen)."""
        what = str(body.get("what") or "")
        if what not in DISMISS:
            raise HTTPException(400, f"what: one of {', '.join(DISMISS)}")
        runner.dismiss_schedule(sid, what)
        return {"ok": True}

    @app.post("/api/schedules/test-read", dependencies=[Depends(csrf)])
    async def schedule_test_read(body: dict[str, Any]) -> dict[str, Any]:
        """Reads one input with its connector now, as a schedule would (nothing saved): the
        value, or why there is none. Same checks as on save (read actions only)."""
        try:
            src = sch.InputSource.model_validate(body)
            if src.kind() != "action":
                raise MsgError(msg("schedule.input_action", "an input read by a connector needs the "
                                   "connector, its action and the field to take"))
            problems = _check_action("input", src)
            if problems:
                raise MsgError(*problems)
        except (ValidationError, MsgError) as e:
            raise _problems(e) from e
        _audit_read("test", str(src.connector), str(src.action), list(src.params))
        r = await try_read(src)
        if r["ok"]:
            v = r.pop("value")
            r["value"] = (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))[:500]
            r["type"] = "list" if isinstance(v, list) else "number" if isinstance(v, int | float)                 else "json" if isinstance(v, dict) else "text"
        return r

    @app.post("/api/notify-test", dependencies=[Depends(csrf)])
    async def notify_test(body: dict[str, Any]) -> dict[str, Any]:
        """A test desktop notification (the person sees that it works on this computer)."""
        return {"ok": notify.desktop("Agent Flow Studio", str(body.get("text") or "")[:200]
                                     or "Test notification")}

    @app.get("/api/schedules-attention")
    def schedules_attention() -> dict[str, Any]:
        """Missed times, schedules that keep skipping, scheduled runs to tell the person about."""
        return runner.schedule_attention()
