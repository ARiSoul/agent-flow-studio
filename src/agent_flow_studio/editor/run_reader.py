"""Read-only run tools for the editor's assistants: what a run did and why it failed.

The flow assistant reads the runs of its flow (and of the subflows the flow uses); the Board's
assistant reads every run of the current workspace. They read the saved events
(`runs/<id>/events.jsonl`, the last run in the folder), the outputs and the run's text files.
Everything is masked (secrets, emails, phones); nothing is written; the audit keeps names only.
"""
from __future__ import annotations

import time
from typing import Any

from claude_agent_sdk import tool

from ..config import settings
from ..context_sources import masked
from ..tools import io as io_tool
from ..tools.common import err, ok
from ..tools.guards import safe_artifact_path
from .runs.events import _last_run_events, list_run_files, run_file
from .runs.model import error_hint

PIECE = 20_000       # characters of a step's log per read
MAX_RUNS = 30
MAX_VALUE = 400      # characters of an output value in a run's summary
MAX_FILE = 40_000    # characters of a run file per read
ERRORS_PER_STEP = 8

READ_ONLY = {"view_runs", "view_run", "view_run_file"}


def _events(run_id: str) -> list[dict[str, Any]]:
    try:
        path = safe_artifact_path(settings.runs_dir, run_id, "events.jsonl")
    except ValueError as e:
        raise ValueError(f"no run {run_id!r}") from e
    events = _last_run_events(path)
    if not events:
        raise ValueError(f"no run {run_id!r} in this workspace")
    return events


def _check(events: list[dict[str, Any]], run_id: str, flows: set[str] | None) -> None:
    if flows is not None and events[0].get("flow") not in flows:
        raise ValueError(f"the run {run_id!r} is of another flow ({events[0].get('flow')}); "
                         f"you can read the runs of: {', '.join(sorted(flows))}")


def _short(v: Any, n: int = MAX_VALUE) -> str:
    s = v if isinstance(v, str) else repr(v)
    return masked(s if len(s) <= n else s[:n - 1] + "…")


def list_runs(runner: Any, flows: set[str] | None, limit: int = 20) -> list[dict[str, Any]]:
    """The newest runs (of these flows, or every flow): what History shows of each."""
    by_flow = runner.past_by_flow()
    rows = [r for f, rs in by_flow.items() if flows is None or f in flows for r in rs]
    rows.sort(key=lambda r: r.get("started") or 0, reverse=True)
    keep = ("input", "flow", "status", "failed", "gate", "message", "mode", "target", "cost")
    out = []
    for r in rows[:max(1, min(limit, MAX_RUNS))]:
        row = {k: r[k] for k in keep if r.get(k) not in (None, "")}
        row["run_id"] = row.pop("input")
        if r.get("started"):
            row["started"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["started"]))
        if "message" in row:
            row["message"] = _short(row["message"], 300)
        out.append(row)
    return out


def _line(e: dict[str, Any], t0: float) -> str | None:
    """One log line of a step's event (None: an event the log does not show)."""
    t = e.get("type")
    at = f"+{float(e.get('ts') or t0) - t0:.1f}s"
    if t == "delegate":
        return f"{at} started: {_short(e.get('task') or '', 300)}"
    if t == "text":
        return f"{at} said: {_short(e.get('text') or '', 1_500)}"
    if t == "tool":
        return f"{at} tool {e.get('tool')}" + (f" ({_short(e['detail'], 200)})" if e.get("detail")
                                               else "")
    if t == "tool_error":
        return f"{at} tool {e.get('tool')} FAILED: {_short(e.get('error') or '', 1_000)}"
    if t == "agent_done":
        if e.get("error"):
            return f"{at} step FAILED: {_short(e.get('message') or '', 2_000)}"
        return f"{at} step done"
    if t == "agent_blocked":
        return f"{at} blocked: {_short(e.get('message') or e.get('reason') or '', 500)}"
    if t == "result":
        return (f"{at} session ended: {e.get('subtype')}, {e.get('turns')} turns"
                + (", error" if e.get("is_error") else "")
                + (f", {e['denials']} tool calls denied" if e.get("denials") else ""))
    if t in ("approval", "approval_result", "question", "answer", "assumption", "retry",
             "retry_skipped", "paused", "outputs", "route_error", "loop_limit", "skipped"):
        rest = {k: v for k, v in e.items() if k not in ("run", "i", "ts", "type", "agent",
                                                       "session", "id", "values")}
        return f"{at} {t}: {_short(rest, 600)}"
    return None


def _node(e: dict[str, Any]) -> str | None:
    n = e.get("agent") or e.get("node")
    return str(n) if n else None


def read_run(runner: Any, run_id: str, flows: set[str] | None, step: str | None = None,
             offset: int = 0) -> dict[str, Any]:
    """A run's summary (status, end message, each step with its errors), or one step's log."""
    events = _events(run_id)
    _check(events, run_id, flows)
    start = events[0]
    t0 = float(start.get("ts") or 0)
    ends = [e for e in events if e.get("type") == "end"]
    end = ends[-1] if ends else None
    if step:
        lines = [x for e in events if _node(e) == step and (x := _line(e, t0))]
        if not lines:
            raise ValueError(f"the run has no step {step!r}")
        text = "\n".join(lines)
        o = max(0, int(offset or 0))
        more = o + PIECE < len(text)
        return {"run_id": run_id, "step": step, "log": text[o:o + PIECE], "more": more,
                "next_offset": o + PIECE if more else None,
                "outputs": {k: _short(v) for k, v in io_tool.outputs(run_id, step).items()}}
    steps: dict[str, dict[str, Any]] = {}
    for e in events:
        n, t = _node(e), e.get("type")
        if not n or t not in ("delegate", "agent_done", "tool", "tool_error", "agent_blocked",
                              "approval_result", "result"):
            continue
        s = steps.setdefault(n, {"state": "running", "tools": 0})
        if t == "delegate":
            s["state"] = "running"
        elif t == "agent_done":
            s["state"] = "failed" if e.get("error") else "done"
            if e.get("error"):
                s["error"] = _short(e.get("message") or "", 2_000)
        elif t == "tool":
            s["tools"] += 1
        elif t == "tool_error":
            errs = s.setdefault("tool_errors", [])
            if len(errs) < ERRORS_PER_STEP:
                errs.append(f"{e.get('tool')}: {_short(e.get('error') or '', 300)}")
        elif t == "approval_result" and not e.get("approved"):
            s.setdefault("refused_writes", 0)
            s["refused_writes"] += 1
        elif t == "result" and e.get("is_error"):
            s["session"] = f"ended with {e.get('subtype')}"
    status = str(end.get("status")) if end else "running or stopped without an end"
    message = str((end or {}).get("message") or "")
    out: dict[str, Any] = {
        "run_id": run_id, "flow": start.get("flow"), "status": status,
        "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)) if t0 else None,
        "mode": start.get("mode"), "execution": start.get("execution"),
        "model": start.get("model"), "workspace": start.get("workspace"),
        "environment": start.get("environment"), "steps": steps,
    }
    if message:
        out["end_message"] = _short(message, 3_000)
    if error_hint(message) == "auth":
        out["hint"] = ("Claude Code is not signed in or its sign-in expired: the person runs "
                       "`claude` in a terminal and signs in again.")
    elif error_hint(message) == "cli":
        out["hint"] = ("Claude Code could not be started (a setup problem, not the flow): the "
                       "person updates or reinstalls the studio and restarts the editor. Do not "
                       "change the flow for it.")
    if (end or {}).get("gate"):
        out["gate"] = end["gate"]
    out["next"] = ("Read a step's full log with view_run(run_id, step). Explain the cause with "
                   "the step and the log line; propose the change to the flow.")
    return out


def read_run_file(run_id: str, path: str, flows: set[str] | None, offset: int = 0
                  ) -> dict[str, Any]:
    """A text file of a run (its agents' files, outputs, inputs), in pieces."""
    _check(_events(run_id), run_id, flows)
    if not path:
        return {"run_id": run_id, "files": list_run_files(run_id)}
    f, kind = run_file(run_id, path)
    if not kind.startswith("text/") and kind != "image/svg+xml":
        raise ValueError(f"{path} is not a text file ({kind})")
    text = f.read_text(encoding="utf-8", errors="replace")
    o = max(0, int(offset or 0))
    more = o + MAX_FILE < len(text)
    return {"run_id": run_id, "path": path, "text": masked(text[o:o + MAX_FILE]), "more": more,
            "next_offset": o + MAX_FILE if more else None}


_S = {"type": "string"}


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or []}


def run_tools(runner: Any, flows: set[str] | None) -> list[Any]:
    """The three run tools for an assistant's MCP server. `flows`: the flows whose runs it may
    read (None: every flow of the workspace)."""
    which = "this flow's" if flows is not None else "the workspace's"

    @tool("view_runs", f"Lists {which} newest runs: run_id, flow, status, failed step, end "
          "message, when. Read-only.", _schema({"limit": {"type": "integer"}}))
    async def view_runs(a: dict) -> dict:
        return ok(list_runs(runner, flows, int(a.get("limit") or 20)))

    @tool("view_run", "Reads a run: status, end message, each step (state, error, tool errors). "
          f"With 'step': that step's full log ({PIECE} characters at a time; 'offset' = "
          "next_offset) and its outputs. Read-only; secrets masked.",
          _schema({"run_id": _S, "step": _S, "offset": {"type": "integer"}}, ["run_id"]))
    async def view_run(a: dict) -> dict:
        try:
            return ok(read_run(runner, a["run_id"], flows, a.get("step") or None,
                               a.get("offset") or 0))
        except (ValueError, OSError) as e:
            return err(str(e))

    @tool("view_run_file", "Lists a run's files (no path) or reads one text file of it "
          "(files/…, outputs/…, inputs/…), in pieces. Read-only; secrets masked.",
          _schema({"run_id": _S, "path": _S, "offset": {"type": "integer"}}, ["run_id"]))
    async def view_run_file(a: dict) -> dict:
        try:
            return ok(read_run_file(a["run_id"], a.get("path") or "", flows,
                                    a.get("offset") or 0))
        except (ValueError, OSError) as e:
            return err(str(e) or "no such file")

    return [view_runs, view_run, view_run_file]
