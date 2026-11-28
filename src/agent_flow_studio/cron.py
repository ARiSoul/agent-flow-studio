"""Cron expressions (5 fields: minute hour day-of-month month day-of-week), pure Python.

Each field takes `*`, numbers, ranges `a-b`, lists `a,b`, steps `*/n` or `a-b/n`, and names for
months (`jan`…) and days (`sun`…; 0 and 7 are Sunday). As in cron, when both day fields are
restricted a day matches either of them. Times are the machine's local time (see schedules.py).
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WEEKDAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
FIELDS = [("minute", 0, 59, None), ("hour", 0, 23, None), ("day of month", 1, 31, None),
          ("month", 1, 12, MONTHS), ("day of week", 0, 7, WEEKDAYS)]
MAX_YEARS = 5  # a rule that matches nothing in 5 years (Feb 30) is refused


class CronError(ValueError):
    pass


@dataclass(frozen=True)
class Cron:
    minutes: tuple[int, ...]
    hours: tuple[int, ...]
    mdays: frozenset[int]
    months: frozenset[int]
    wdays: frozenset[int]  # 0 = Monday … 6 = Sunday (Python's weekday())
    mday_any: bool
    wday_any: bool

    def day_matches(self, d: datetime) -> bool:
        if d.month not in self.months:
            return False
        dom, dow = d.day in self.mdays, d.weekday() in self.wdays
        if self.mday_any and self.wday_any:
            return True
        if self.mday_any:
            return dow
        if self.wday_any:
            return dom
        return dom or dow  # both restricted: either one (cron's rule)

    def min_gap(self) -> int:
        """The shortest time between two runs, in minutes (an upper bound check: same hour,
        and from the last minute of an hour to the first of the next one)."""
        ms = self.minutes
        gaps = [b - a for a, b in pairwise(ms)]
        consecutive_hours = len(self.hours) == 24 or any(
            b - a == 1 for a, b in pairwise(self.hours)) or (0 in self.hours and 23 in self.hours)
        if consecutive_hours:
            gaps.append(60 - ms[-1] + ms[0])
        return min(gaps) if gaps else 24 * 60


def _field(text: str, name: str, lo: int, hi: int, names: list[str] | None) -> tuple[set[int], bool]:
    out: set[int] = set()
    any_ = text.startswith("*")  # like cron: "*/2" in a day field still counts as "any day"

    def num(s: str) -> int:
        s = s.strip().lower()
        if names and s in names:
            return names.index(s) + (1 if name == "month" else 0)
        if not s.isdigit():
            raise CronError(f"{name}: {s!r} is not a number")
        v = int(s)
        if not lo <= v <= hi:
            raise CronError(f"{name}: {v} is out of {lo}–{hi}")
        return v
    for part in text.split(","):
        if not part:
            raise CronError(f"{name}: an empty item")
        rng, _, step_s = part.partition("/")
        step = num(step_s) if step_s else 1
        if step_s and step < 1:
            raise CronError(f"{name}: the step must be 1 or more")
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            x, y = rng.split("-", 1)
            a, b = num(x), num(y)
            if a > b:
                raise CronError(f"{name}: {a}-{b} goes backwards")
        else:
            a = num(rng)
            b = hi if step_s else a
        out.update(range(a, b + 1, step))
    return out, any_


def parse(expr: str) -> Cron:
    parts = expr.split()
    if len(parts) != 5:
        raise CronError(f"5 fields are needed (minute hour day month weekday), not {len(parts)}")
    sets = [_field(p, *f) for p, f in zip(parts, FIELDS, strict=True)]
    (mi, _), (ho, _), (md, md_any), (mo, _), (wd, wd_any) = sets
    wdays = frozenset((d - 1) % 7 for d in wd)  # cron 0/7 = Sunday, 1 = Monday → Python's 6, 0
    c = Cron(tuple(sorted(mi)), tuple(sorted(ho)), frozenset(md), frozenset(mo), wdays, md_any, wd_any)
    if next(times(c, datetime.now().timestamp()), None) is None:
        raise CronError("it never matches a real day (e.g. 30 February)")
    return c


def times(c: Cron, after: float, end: float | None = None) -> Iterator[float]:
    """The times strictly after `after` (and up to `end`), in order."""
    from .schedules import _at, _local  # the same local-time rules as the other kinds
    day = _local(after).replace(hour=0, minute=0, second=0, microsecond=0)
    last_day = day + timedelta(days=366 * MAX_YEARS)
    seen = -1.0
    while day <= last_day:
        if end is not None and day.timestamp() > end + 86400:
            return
        if c.day_matches(day):
            for h in c.hours:
                for m in c.minutes:
                    ts = _at(day, f"{h:02d}:{m:02d}")
                    if ts <= after or ts <= seen:  # in the spring gap two times can meet
                        continue
                    if end is not None and ts > end:
                        return
                    seen = ts
                    yield ts
        day += timedelta(days=1)
