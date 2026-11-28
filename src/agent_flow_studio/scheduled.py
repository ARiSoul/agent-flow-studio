"""What a Windows Task Scheduler task runs for a schedule with the studio closed:

    pythonw -m agent_flow_studio.scheduled --schedule <id> --workspace <name>

If the studio is open, the run goes to it (`POST /api/schedules/<id>/run-now`, so the queue,
"one run at a time" and the person's approvals apply). Otherwise the run happens here, headless:
the same runner, its events in runs/ (History shows it), and a write that needs approval is
denied (nobody to approve). One headless run at a time on this machine (a lock file); the next
one waits for it. Exit codes: 0 started, 1 error, 2 skipped (its last run still goes), 3 not a
schedule that runs with the studio closed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import schedules as sch
from . import workspaces
from .config import settings  # module level: the tests' runs-folder safety net replaces it

LOCK_WAIT = 6 * 3600  # a headless run waits at most this long for the one before it
POLL = 10  # seconds between two looks at the lock


def _lock_file() -> Path:
    return sch.headless_file()


def _take_lock() -> str | None:
    """The lock of the one headless run on this machine: its token, or None after LOCK_WAIT. A
    lock nobody touched for HEADLESS_STALE seconds belonged to a process that died: it is moved
    aside atomically (only one waiter wins), and put back if it turned out to be fresh."""
    f = _lock_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    token = f"{os.getpid()}-{time.time_ns()}"
    end = time.time() + LOCK_WAIT
    while time.time() < end:
        try:
            fd = os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, token.encode())
            os.close(fd)
            return token
        except FileExistsError:
            pass
        try:
            seen = f.read_text(encoding="utf-8")
            if time.time() - f.stat().st_mtime > sch.HEADLESS_STALE:
                aside = f.with_name(f"headless.stale.{token}")
                os.replace(f, aside)  # atomic: one waiter moves it
                if aside.read_text(encoding="utf-8") == seen:
                    aside.unlink(missing_ok=True)
                    continue
                os.replace(aside, f)  # it was a new, fresh lock: give it back
        except OSError:
            pass
        time.sleep(POLL)
    return None


def _release(token: str) -> None:
    f = _lock_file()
    try:
        if f.read_text(encoding="utf-8") == token:
            f.unlink()
    except OSError:
        pass


async def _keep_lock() -> None:
    while True:
        await asyncio.sleep(30)
        try:
            os.utime(_lock_file())
        except OSError:
            return


def _hand_to_studio(url: str, ws: str, sid: str) -> int | None:
    """The open studio runs it; None when it does not answer (then it runs here)."""
    req = urllib.request.Request(
        f"{url}api/schedules/{sid}/run-now", data=json.dumps({"how": "system"}).encode(),
        method="POST", headers={"Content-Type": "application/json", "X-Flow-Editor": "1",
                                "Cookie": f"afs_ws={ws}"})
    try:
        with urllib.request.urlopen(req, timeout=30):
            return 0
    except urllib.error.HTTPError as e:
        return 2 if e.code == 409 else 1
    except (urllib.error.URLError, OSError, TimeoutError):
        return None


async def run_here(ws: Any, s: sch.Schedule) -> int:
    from .builder.compile import flows_dir
    from .editor.runner import Runner
    runner = Runner(flows_dir().resolve())
    runner.headless = True
    now = time.time()
    with workspaces.using(ws):
        root = workspaces.scoped(settings.runs_dir)
        last = await runner._fire_async(ws, s, now, "system")
        state = sch.load_state(root)
        st = state.setdefault(s.id, {})
        st["last"], st["checked"] = last, now
        st.pop("error_seen", None)
        sch.save_state(root, state)
    if last["outcome"] == "error":
        runner._tell_desktop(ws, s, "error", "")
        return 1
    if last["outcome"] == "skipped":
        return 2
    for r in list(runner.runs.values()):  # wait for the run (its end is told as the schedule says)
        while r.task and not r.task.done():
            await asyncio.sleep(1)
    while runner._sched_tasks:  # the notice sent after it
        await asyncio.sleep(0.5)
    return 0


def main(argv: list[str] | None = None) -> int:
    """The task's entry: never a silent failure (pythonw has no console)."""
    try:
        return _main(argv)
    except SystemExit:
        raise
    except BaseException as e:  # noqa: BLE001 — recorded on the schedule, then the task ends
        try:
            a = _parser().parse_known_args(argv)[0]
            ws = workspaces.get_or_none(a.workspace)
            if ws is not None:
                _record(ws, a.schedule, "error", f"{type(e).__name__}: {e}")
        except BaseException:  # noqa: BLE001, S110 — nothing more can be done
            pass
        return 1


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent_flow_studio.scheduled",
                                description="Runs a schedule (what the Windows Task Scheduler starts).")
    p.add_argument("--schedule", required=True)
    p.add_argument("--workspace", default=workspaces.STUDIO)
    return p


def _main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    ws = workspaces.get_or_none(a.workspace)
    s = sch.load_all(a.workspace).get(a.schedule) if ws else None
    if ws is None or s is None or s.mode != "system" or not s.enabled:
        print("not a schedule that runs with the studio closed", file=sys.stderr)
        return 3
    url = sch.studio_url()
    if url:
        code = _hand_to_studio(url, ws.name, s.id)
        if code is not None:
            return code
    token = _take_lock()
    if token is None:
        _record(ws, s.id, "skipped", "another scheduled run kept going for more than 6 hours")
        return 2

    async def go() -> int:
        keep = asyncio.create_task(_keep_lock())
        try:
            return await run_here(ws, s)
        finally:
            keep.cancel()
    try:
        return asyncio.run(go())
    finally:
        _release(token)


def _record(ws: Any, sid: str, outcome: str, message: str) -> None:
    """What happened, where the person sees it (the schedule's last start) and in a log next to
    its state (a run with no console says nothing otherwise). Masked; never a value."""
    from .editor.runs.scheduling import mask
    text = mask(message)[:300]
    with workspaces.using(ws):
        root = workspaces.scoped(settings.runs_dir)
        state = sch.load_state(root)
        st = state.setdefault(sid, {})
        st["last"] = {"ts": time.time(), "due": time.time(), "how": "system", "outcome": outcome,
                      "message": text}
        st.pop("error_seen", None)
        sch.save_state(root, state)
        try:
            log = sch.state_file(root).with_name(f"{sid}.log")
            with log.open("a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {outcome}: {text}\n")
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
