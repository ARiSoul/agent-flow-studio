// Schedules in words and the shapes the API gives (GET /api/schedules). Pure, so it is tested
// alone: "Daily at 08:00", "Mon, Wed at 09:30", "Every 15 minutes"; the next time in words.

import type { MessageKey } from "./i18n/en";

export type When = { kind: "daily" | "weekly" | "every"; time: string; days: string[]; every: number; unit: "minutes" | "hours" };
export type InputSource = { value?: unknown; flow?: string; output?: string };
export type Outcome = { ts: number; due: number; how: "schedule" | "now"; outcome: "started" | "queued" | "skipped" | "error";
  message?: string; input?: string; run?: string };
export type Schedule = {
  id: string; flow: string; title: string; enabled: boolean; mode: "studio"; env?: string | null; when: When;
  inputs: Record<string, InputSource>; missed: "ask"; notice: "problems" | "always" | "never"; anchor?: number;
  next?: number | null; last?: Outcome | null; missed_times?: { count: number; first: number; last: number } | null; skips?: number;
};
export type Missed = { schedule: string; flow: string; title: string; count: number; first: number; last: number };
export type Skipping = { schedule: string; flow: string; title: string; skips: number; since?: number };
export type Ended = { schedule: string; flow: string; title: string; id: string; input: string; status: string; ended: number;
  message?: string | null };
export type Failed = { schedule: string; flow: string; title: string; message?: string | null; ts?: number };
export type Attention = { missed: Missed[]; errors: Failed[]; skipping: Skipping[]; ended: Ended[]; loaded?: boolean };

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
  return { kind: "daily", time: "09:00", days: [...WEEKDAYS], every: 1, unit: "hours" };
}

/** The schedule's rule in words. */
export function whenText(w: When, t: T, locale: string): string {
  const time = timeText(w.time, locale);
  if (w.kind === "every") return t(w.unit === "minutes" ? "sched.everyMinutes" : "sched.everyHours", { n: w.every });
  if (w.kind === "daily") return t("sched.dailyAt", { time });
  const days: string[] = DAYS.filter((d) => w.days.includes(d));
  if (days.length === 7) return t("sched.dailyAt", { time });
  if (days.length === 5 && WEEKDAYS.every((d) => days.includes(d))) return t("sched.weekdaysAt", { time });
  return t("sched.daysAt", { days: days.map((d) => dayName(d, locale)).join(", "), time });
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
  const { next: _n, last: _l, skips: _s, missed_times: _m, ...rest } = s;
  return rest;
}
