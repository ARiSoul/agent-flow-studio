// Unit tests of the schedules in words (node --test; Node runs TypeScript directly).
import assert from "node:assert/strict";
import { test } from "node:test";
import { dayName, describeCron, failedText, momentText, needsYou, outcomeKey, stable, timeText, whenText, type When } from "../src/schedText.ts";

const t = (key: string, vars: Record<string, string | number> = {}) =>
  `${key}(${Object.entries(vars).map(([k, v]) => `${k}=${v}`).join(",")})`;
const w = (x: Partial<When>): When => ({ kind: "daily", time: "09:00", days: [], every: 1, unit: "hours", ...x });

test("the rule in words", () => {
  assert.equal(whenText(w({}), t as never, "en"), "sched.dailyAt(time=9:00 AM)");
  assert.equal(whenText(w({ kind: "weekly", days: ["fri", "mon", "tue", "wed", "thu"] }), t as never, "en"), "sched.weekdaysAt(time=9:00 AM)");
  assert.equal(whenText(w({ kind: "weekly", days: ["sun", "mon"] }), t as never, "en"), "sched.daysAt(days=Mon, Sun,time=9:00 AM)");
  assert.equal(whenText(w({ kind: "weekly", days: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] }), t as never, "en"), "sched.dailyAt(time=9:00 AM)");
  assert.equal(whenText(w({ kind: "every", every: 15, unit: "minutes" }), t as never, "en"), "sched.everyMinutes(n=15)");
});

test("day names follow the language", () => {
  assert.equal(dayName("mon", "en"), "Mon");
  assert.equal(dayName("sun", "en", "long"), "Sunday");
  assert.match(dayName("mon", "pt-PT"), /^seg/);
});

test("a moment near now in words", () => {
  const now = new Date(2026, 2, 2, 12, 0).getTime() / 1000;
  const at = (d: number, h: number) => new Date(2026, 2, d, h, 0).getTime() / 1000;
  assert.match(momentText(at(2, 15), now, t as never, "en"), /^sched\.today\(time=/);
  assert.match(momentText(at(3, 9), now, t as never, "en"), /^sched\.tomorrow\(time=/);
  assert.match(momentText(at(1, 9), now, t as never, "en"), /^sched\.yesterday\(time=/);
  assert.doesNotMatch(momentText(at(9, 9), now, t as never, "en"), /^sched\./);
});

test("one time format, and one count of what needs you", () => {
  assert.equal(timeText("09:00", "en"), "9:00 AM");
  assert.equal(timeText("09:00", "pt-PT"), "9:00");
  const e = { schedule: "a", flow: "f", title: "" };
  assert.equal(needsYou({ missed: [{ ...e, count: 2, first: 1, last: 2 }], errors: [e], skipping: [{ ...e, skips: 3 }],
    ended: [{ ...e, id: "1", input: "r", status: "done", ended: 1 }, { ...e, id: "2", input: "r2", status: "error", ended: 1 }] }), 3);
});

test("outcomes and the saved-form check", () => {
  assert.deepEqual(outcomeKey({ ts: 1, due: 1, how: "schedule", outcome: "skipped" }), { key: "sched.outSkipped", tone: "warn" });
  assert.equal(stable({ b: 1, a: { d: null, c: [2, 1] } }), stable({ a: { c: [2, 1] }, b: 1 }));
});

test("common cron rules said in words", () => {
  const say = (x: string) => describeCron(x, t as never, "en");
  assert.equal(say("0 18 * * fri"), "sched.daysAt(days=Fri,time=6:00 PM)");
  assert.equal(say("0 9 * * 1-5"), "sched.weekdaysAt(time=9:00 AM)");
  assert.equal(say("30 7 * * *"), "sched.dailyAt(time=7:30 AM)");
  assert.equal(say("0 7 1 * *"), "sched.cronMonthDay(day=1,time=7:00 AM)");
  assert.equal(say("*/30 8-18 * * 1-5"), "sched.everyMinutes(n=30), 8:00 AM–6:59 PM, Mon–Fri");
  assert.equal(say("0 0 1 jan *"), null);  // not a common shape: the expression is shown
});

test("a failed item: a moved flow says where and has no Dismiss (pausing or deleting ends it)", () => {
  const base = { schedule: "s1", flow: "f", title: "Daily", message: "the flow was moved…" };
  assert.deepEqual(failedText({ ...base, kind: "moved", path: "app/.claude/skills/f" }, t as never),
    { title: "sched.movedTitle(name=Daily)", body: "sched.movedBody(path=app/.claude/skills/f)", dismiss: false });
  assert.deepEqual(failedText({ ...base, kind: "task" }, t as never),
    { title: "sched.taskTitle(name=Daily)", body: "the flow was moved…", dismiss: true });
  assert.equal(failedText({ ...base, title: "" }, t as never).title, "sched.errorTitle(name=f)");
});
