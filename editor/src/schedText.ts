// Schedules in words and the shapes the API gives (GET /api/schedules). Pure, so it is tested
// alone: "Daily at 08:00", "Mon, Wed at 09:30", "Every 15 minutes"; the next time in words.

import type { MessageKey } from "./i18n/en";

export type When = { kind: "daily" | "weekly" | "every" | "cron"; time: string; days: string[]; every: number;
  unit: "minutes" | "hours"; cron?: string };
/** A fixed value · the last finished run of a flow (flow + output) · a connector's read action. */
export type InputSource = { value?: unknown; flow?: string; output?: string;
  connector?: string; action?: string; params?: Record<string, string>; field?: string; match?: string };
export const sourceKind = (s?: InputSource | null): "value" | "run" | "action" =>
  s?.connector != null ? "action" : s?.flow != null ? "run" : "value";
export type Outcome = { ts: number; due: number; how: "schedule" | "now"; outcome: "started" | "queued" | "skipped" | "error";
  message?: string; input?: string; run?: string };
/** A message sent with a connector when a run ends, approved by the person (the approval itself
 * stays on the server; the page only learns `notice_approved`). */
export type NoticeAction = { connector: string; action: string; params: Record<string, string>; on: "problems" | "always" };
export type Schedule = {
  mode: "studio" | "system";
  lang?: string;
  notice_action?: NoticeAction | null;
  notice_approved?: boolean;
  notice_sent?: { ts: number; ok: boolean; error?: string | null } | null;
  /** Mode system: the Windows task (registered · missing · changed · unavailable · paused). */
  system?: string; system_task?: string;
  /** Also as a desktop notification (a Windows toast), while the studio is open. */
  desktop?: boolean;
  id: string; flow: string; title: string; enabled: boolean; env?: string | null; when: When;
  inputs: Record<string, InputSource>; missed: "ask"; notice: "problems" | "always" | "never"; anchor?: number;
  next?: number | null; last?: Outcome | null; missed_times?: { count: number; first: number; last: number } | null; skips?: number;
};
export type Missed = { schedule: string; flow: string; title: string; count: number; first: number; last: number };
export type Skipping = { schedule: string; flow: string; title: string; skips: number; since?: number };
export type Ended = { schedule: string; flow: string; title: string; id: string; input: string; status: string; ended: number;
  message?: string | null };
export type Failed = { schedule: string; flow: string; title: string; message?: string | null; ts?: number;
  /** "notice": the schedule's message did not go (the run itself is fine). "moved": the flow
   * moved to Claude Code (`path`), so the schedule stopped; it stays until paused or deleted. */
  kind?: "notice" | "task" | "moved"; path?: string };
export type Attention = { missed: Missed[]; errors: Failed[]; skipping: Skipping[]; ended: Ended[]; loaded?: boolean };

/** The title and text of a failed item (the Run panel card and the Board row say the same);
 * `dismiss`: false when only pausing or deleting the schedule ends it. */
export function failedText(e: Failed, t: T):
  { title: string; body: string; dismiss: boolean } {
  const name = e.title || e.flow;
  if (e.kind === "moved") return { title: t("sched.movedTitle", { name }), body: t("sched.movedBody", { path: e.path ?? "" }), dismiss: false };
  const key = e.kind === "notice" ? "sched.noticeTitle" : e.kind === "task" ? "sched.taskTitle" : "sched.errorTitle";
  return { title: t(key, { name }), body: e.message ?? "", dismiss: true };
}

/** How many things of the schedules wait for you (the same count everywhere): missed times, a
 * start that failed, a scheduled run that did not end well. */
export function needsYou(a: Attention): number {
  return a.missed.length + a.errors.length + a.ended.filter((e) => e.status !== "done").length;
}

/** A time of day ("09:00") in the UI language, the same way as every date of the schedules. */
export function timeText(hhmm: string, locale: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  if (!Number.isFinite(h) || !Number.isFinite(m)) return hhmm;
  return new Date(2024, 0, 1, h, m).toLocaleTimeString(locale, TIME);
}
const TIME: Intl.DateTimeFormatOptions = { hour: "numeric", minute: "2-digit" };

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
export const WEEKDAYS: readonly string[] = ["mon", "tue", "wed", "thu", "fri"];

type T = (key: MessageKey, vars?: Record<string, string | number>) => string;

/** A day's short name in the UI language (2024-01-01 was a Monday). */
export function dayName(day: string, locale: string, width: "short" | "long" = "short"): string {
  const i = DAYS.indexOf(day as (typeof DAYS)[number]);
  return new Intl.DateTimeFormat(locale, { weekday: width, timeZone: "UTC" }).format(new Date(Date.UTC(2024, 0, 1 + i)));
}

export function blankWhen(): When {
  return { kind: "daily", time: "09:00", days: [...WEEKDAYS], every: 1, unit: "hours", cron: "0 9 * * 1-5" };
}

/** The schedule's rule in words. */
export function whenText(w: When, t: T, locale: string): string {
  const time = timeText(w.time, locale);
  if (w.kind === "cron") return describeCron(w.cron ?? "", t, locale) ?? t("sched.cronCustom", { expr: (w.cron ?? "").trim() });
  if (w.kind === "every") return t(w.unit === "minutes" ? "sched.everyMinutes" : "sched.everyHours", { n: w.every });
  if (w.kind === "daily") return t("sched.dailyAt", { time });
  const days: string[] = DAYS.filter((d) => w.days.includes(d));
  if (days.length === 7) return t("sched.dailyAt", { time });
  if (days.length === 5 && WEEKDAYS.every((d) => days.includes(d))) return t("sched.weekdaysAt", { time });
  return t("sched.daysAt", { days: days.map((d) => dayName(d, locale)).join(", "), time });
}

const CRON_DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat", "sun"];

/** The days of a cron day-of-week field ("1-5", "mon,fri", "0"), or null when it is not simple. */
function cronDays(f: string): string[] | null {
  if (f === "*") return [...DAYS];
  const out = new Set<string>();
  const one = (x: string) => { const n = /^\d$/.test(x) ? Number(x) : CRON_DAYS.indexOf(x.toLowerCase()); return n >= 0 && n <= 7 ? n : null; };
  for (const part of f.split(",")) {
    const [a, b] = part.split("-");
    const x = one(a), y = b === undefined ? x : one(b);
    if (x === null || y === null || y < x || part.includes("/")) return null;
    for (let n = x; n <= y; n++) out.add(CRON_DAYS[n]);
  }
  return DAYS.filter((d) => out.has(d));
}

/** A cron rule in words when it has a common shape ("Fridays at 6:00 PM", "Every 30 minutes,
 * 8:00 AM–6:59 PM, Mon–Fri", "Day 1 of each month at 7:00 AM"); null for any other rule. */
export function describeCron(expr: string, t: T, locale: string): string | null {
  const f = expr.trim().split(/\s+/);
  if (f.length !== 5 || f[3] !== "*") return null;
  const [mi, ho, dom, , dow] = f;
  const days = cronDays(dow);
  if (!days || !days.length) return null;
  const num = (s: string) => (/^\d{1,2}$/.test(s) ? Number(s) : null);
  const hhmm = (h: number, m: number) => `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
  const dayText = days.length === 7 ? "" : days.length === 5 && WEEKDAYS.every((d) => days.includes(d))
    ? `${dayName("mon", locale)}–${dayName("fri", locale)}` : days.map((d) => dayName(d, locale)).join(", ");
  const m = num(mi), h = num(ho), d = num(dom);
  if (m !== null && h !== null && m < 60 && h < 24) {
    const time = timeText(hhmm(h, m), locale);
    if (d !== null && dow === "*") return t("sched.cronMonthDay", { day: d, time });
    if (dom !== "*") return null;
    if (days.length === 7) return t("sched.dailyAt", { time });
    if (dayText.includes("–")) return t("sched.weekdaysAt", { time });
    return t("sched.daysAt", { days: dayText, time });
  }
  const every = /^\*\/(\d+)$/.exec(mi);
  if (every && dom === "*") {
    const parts = [t("sched.everyMinutes", { n: Number(every[1]) })];
    const range = /^(\d+)-(\d+)$/.exec(ho);
    if (range) parts.push(`${timeText(hhmm(Number(range[1]), 0), locale)}–${timeText(hhmm(Number(range[2]), 59), locale)}`);
    else if (ho !== "*") return null;
    if (dayText) parts.push(dayText);
    return parts.join(", ");
  }
  return null;
}

/** A moment in words: "today 09:00", "tomorrow 09:00", else the weekday and date. */
export function momentText(ts: number, now: number, t: T, locale: string): string {
  const d = new Date(ts * 1000);
  const time = d.toLocaleTimeString(locale, TIME);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(new Date(now * 1000))) / 86400000);
  if (diff === 0) return t("sched.today", { time });
  if (diff === 1) return t("sched.tomorrow", { time });
  if (diff === -1) return t("sched.yesterday", { time });
  return d.toLocaleString(locale, { weekday: "short", day: "numeric", month: "short", ...TIME });
}

/** What the last start did, as a key and its tone. */
export function outcomeKey(o: Outcome): { key: MessageKey; tone: "ok" | "warn" | "bad" | "" } {
  if (o.outcome === "started") return { key: "sched.outStarted", tone: "ok" };
  if (o.outcome === "queued") return { key: "sched.outQueued", tone: "" };
  if (o.outcome === "skipped") return { key: "sched.outSkipped", tone: "warn" };
  return { key: "sched.outError", tone: "bad" };
}

/** JSON with sorted keys and no empty values (to compare a form with what was saved). */
export function stable(v: unknown): string {
  const norm = (x: unknown): unknown => Array.isArray(x) ? x.map(norm)
    : x && typeof x === "object" ? Object.fromEntries(Object.keys(x).sort()
      .filter((k) => (x as Record<string, unknown>)[k] != null).map((k) => [k, norm((x as Record<string, unknown>)[k])]))
    : x;
  return JSON.stringify(norm(v));
}

/** The body the API saves (no next/last/skips: the machine's state). */
export function saveBody(s: Schedule): Record<string, unknown> {
  const { next: _n, last: _l, skips: _s, missed_times: _m, system: _y, system_task: _k, notice_approved: _a, notice_sent: _t, ...rest } = s;
  return rest;
}
