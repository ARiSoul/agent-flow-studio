"""Schedules that run with the studio closed: one Windows Task Scheduler task per schedule.

The task runs `pythonw -m agent_flow_studio.scheduled --schedule <id> --workspace <ws>` as the
person (logged on, least privilege: no password is stored, nothing runs as an administrator). It
is registered from an XML definition built here (`schtasks /Create /XML`), only when the person
clicks the button and confirms; deleted when the schedule goes back to the studio, is paused or
is deleted. `status` compares what Windows has with what the schedule needs (`changed` when
someone edited the task by hand). Other systems: `available()` is False (stage 3 is Windows).
The ids and names in the command line are checked patterns; every text in the XML is escaped.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from . import cron
from .messages import MsgError, msg

NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
FOLDER = "AgentFlowStudio"
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DAY_TAGS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
            "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
CRON_DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
MAX_TRIGGERS = 48  # a cron rule that needs more is refused for "with the studio closed"


class TaskError(MsgError):
    pass


def _windows() -> bool:
    """Tests replace this (never `os.name`: the whole process would think it is Windows)."""
    return os.name == "nt"


def available() -> bool:
    return _windows() and os.getenv("AFS_SYSTEM_TASKS_OFF") != "1"


def task_name(workspace: str, sid: str) -> str:
    if not SAFE.fullmatch(workspace) or not SAFE.fullmatch(sid):
        raise TaskError(msg("schedule.system_name", "the workspace or schedule name has characters a "
                            "task name cannot have"))
    return f"\\{FOLDER}\\{workspace}-{sid}"


def command(workspace: str, sid: str) -> tuple[str, str, str]:
    """(program, arguments, working folder) of the task: no console window (pythonw)."""
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")
    program = str(quiet if quiet.is_file() else exe)
    task_name(workspace, sid)  # the same checks: only safe characters reach the command line
    return program, f"-m agent_flow_studio.scheduled --schedule {sid} --workspace {workspace}", str(Path.cwd())


def _start(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%dT%H:%M:%S")  # local time, no zone


def _today(hhmm: str) -> str:
    return datetime.now().strftime("%Y-%m-%d") + f"T{hhmm}:00"


def triggers(when: Any, anchor: float) -> list[str]:
    """The XML triggers of a rule; TaskError for a cron rule Windows cannot hold."""
    if when.kind == "daily":
        return [(f"<CalendarTrigger><StartBoundary>{_today(when.time)}</StartBoundary>"
                "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>")]
    if when.kind == "weekly":
        days = "".join(f"<{DAY_TAGS[d]} />" for d in when.days)
        return [(f"<CalendarTrigger><StartBoundary>{_today(when.time)}</StartBoundary><ScheduleByWeek>"
                f"<DaysOfWeek>{days}</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek>"
                "</CalendarTrigger>")]
    if when.kind == "every":
        unit = "M" if when.unit == "minutes" else "H"
        return [(f"<TimeTrigger><StartBoundary>{_start(anchor)}</StartBoundary><Repetition>"
                f"<Interval>PT{when.every}{unit}</Interval><StopAtDurationEnd>false</StopAtDurationEnd>"
                "</Repetition></TimeTrigger>")]
    c = cron.parse(when.cron)
    times = [(h, m) for h in c.hours for m in c.minutes]
    if len(c.months) != 12 or len(times) > MAX_TRIGGERS or (not c.mday_any and not c.wday_any):
        raise TaskError(msg("schedule.system_cron", "this cron rule is too detailed for the Windows "
                            "Task Scheduler (at most {n} times a day, every month, and the day of the "
                            "month or the day of the week, not both); for every N minutes, use Every",
                            n=MAX_TRIGGERS))
    out = []
    for h, m in times:
        start = _today(f"{h:02d}:{m:02d}")
        if not c.mday_any:  # days of the month, every month
            days = "".join(f"<Day>{d}</Day>" for d in sorted(c.mdays))
            months = "".join(f"<{n} />" for n in ("January", "February", "March", "April", "May", "June",
                                                  "July", "August", "September", "October", "November",
                                                  "December"))
            out.append(f"<CalendarTrigger><StartBoundary>{start}</StartBoundary><ScheduleByMonth>"
                       f"<DaysOfMonth>{days}</DaysOfMonth><Months>{months}</Months></ScheduleByMonth>"
                       "</CalendarTrigger>")
        elif c.wday_any:
            out.append(f"<CalendarTrigger><StartBoundary>{start}</StartBoundary><ScheduleByDay>"
                       "<DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>")
        else:
            days = "".join(f"<{CRON_DAYS[(d + 1) % 7]} />" for d in sorted(c.wdays))
            out.append(f"<CalendarTrigger><StartBoundary>{start}</StartBoundary><ScheduleByWeek>"
                       f"<DaysOfWeek>{days}</DaysOfWeek><WeeksInterval>1</WeeksInterval>"
                       "</ScheduleByWeek></CalendarTrigger>")
    return out


def task_xml(s: Any, workspace: str) -> str:
    program, args, folder = command(workspace, s.id)
    name = escape(s.title or s.flow)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="{NS}">
  <RegistrationInfo>
    <Description>Agent Flow Studio schedule: {name} (flow {escape(s.flow)}, workspace {escape(workspace)}). Edit it in the studio, not here.</Description>
  </RegistrationInfo>
  <Triggers>{"".join(triggers(s.when, s.anchor))}</Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>false</StartWhenAvailable>
    <ExecutionTimeLimit>PT12H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(program)}</Command><Arguments>{escape(args)}</Arguments><WorkingDirectory>{escape(folder)}</WorkingDirectory></Exec></Actions>
</Task>
"""


def signature(xml: str) -> tuple[Any, ...]:
    """What matters of a task (what runs, and when), as Windows keeps it or as we build it."""
    root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", xml))  # a str with no encoding line
    q = f"{{{NS}}}"

    def text(e: Any, path: str) -> str:
        x = e.find("/".join(q + p for p in path.split("/")))
        return (x.text or "").strip() if x is not None else ""
    trig = []
    found = root.find(q + "Triggers")
    for t in list(found) if found is not None else []:
        days = sorted(c.tag.replace(q, "") for d in t.iter(q + "DaysOfWeek") for c in d)
        mdays = sorted((c.text or "") for d in t.iter(q + "DaysOfMonth") for c in d)
        trig.append((t.tag.replace(q, ""), text(t, "StartBoundary")[11:16], text(t, "Repetition/Interval"),
                     text(t, "ScheduleByDay/DaysInterval"), tuple(days), tuple(mdays)))
    exe = root.find(f"{q}Actions/{q}Exec")
    who = root.find(f"{q}Principals/{q}Principal")
    sets = root.find(f"{q}Settings")
    return (tuple(sorted(trig)), text(exe, "Command").lower() if exe is not None else "",
            text(exe, "Arguments") if exe is not None else "",
            text(exe, "WorkingDirectory").lower().rstrip("\\") if exe is not None else "",
            (text(who, "LogonType"), text(who, "RunLevel") or "LeastPrivilege") if who is not None else ("", ""),
            tuple(text(sets, k) for k in ("MultipleInstancesPolicy", "StartWhenAvailable",
                                          "ExecutionTimeLimit")) if sets is not None else ())


def _schtasks(args: list[str]) -> tuple[int, str]:
    """Runs schtasks.exe (no shell; arguments as a list). Tests replace this function."""
    r = subprocess.run(["schtasks.exe", *args], capture_output=True, text=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _need() -> None:
    if not available():
        raise TaskError(msg("schedule.system_unavailable", "running with the studio closed needs the "
                            "Windows Task Scheduler (Windows only)"))


def register(s: Any, workspace: str) -> None:
    _need()
    xml = task_xml(s, workspace)
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "task.xml"
        f.write_text(xml, encoding="utf-16")
        code, out = _schtasks(["/Create", "/TN", task_name(workspace, s.id), "/XML", str(f), "/F"])
    if code != 0:
        raise TaskError(msg("schedule.system_failed", "the Task Scheduler refused it: {reason}",
                            reason=out.strip()[:200]))


def unregister(workspace: str, sid: str) -> None:
    """Deletes the task (nothing to do when there is none)."""
    if not available():
        return
    code, out = _schtasks(["/Delete", "/TN", task_name(workspace, sid), "/F"])
    if code != 0 and _schtasks(["/Query", "/TN", task_name(workspace, sid)])[0] == 0:  # still there
        raise TaskError(msg("schedule.system_failed", "the Task Scheduler refused it: {reason}",
                            reason=out.strip()[:200]))


def status(s: Any, workspace: str) -> str:
    """registered · missing · changed (edited outside the studio) · unavailable."""
    if not available():
        return "unavailable"
    code, out = _schtasks(["/Query", "/TN", task_name(workspace, s.id), "/XML"])
    if code != 0:
        return "missing"
    try:
        return "registered" if signature(out) == signature(task_xml(s, workspace)) else "changed"
    except (ET.ParseError, ValueError, TaskError):
        return "changed"
