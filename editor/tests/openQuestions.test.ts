// The questions an agent still waits on (runLines.openQuestions).
import assert from "node:assert/strict";
import { test } from "node:test";
import { openQuestions } from "../src/runLines.ts";
import type { Ev } from "../src/runSteps.ts";

const ev = (type: string, more: Record<string, unknown> = {}) => ({ type, ...more }) as Ev;
const ids = (events: Ev[]) => openQuestions(events).map((e) => e.id);

test("a question waits until it is answered", () => {
  const asked = [ev("start"), ev("delegate", { agent: "a" }), ev("question", { id: "q1", agent: "a" })];
  assert.deepEqual(ids(asked), ["q1"]);
  assert.deepEqual(ids([...asked, ev("answer", { id: "q1", agent: "a", by: "person" })]), []);
});

test("a question of a step that ended or ran again cannot be answered any more", () => {
  const asked = [ev("start"), ev("delegate", { agent: "a" }), ev("question", { id: "q1", agent: "a" })];
  assert.deepEqual(ids([...asked, ev("agent_done", { agent: "a", error: "ended" })]), []);
  assert.deepEqual(ids([...asked, ev("end", { status: "error" }), ev("resume"), ev("delegate", { agent: "a" })]), []);
  assert.deepEqual(ids([...asked, ev("paused", { agent: "a" })]), []);
});

test("another step ending does not close a question", () => {
  const events = [ev("question", { id: "q1", agent: "a" }), ev("agent_done", { agent: "b" }),
    ev("agent_done", { agent: "a", sub: "child" }), ev("question", { id: "q2", agent: "b" })];
  assert.deepEqual(ids(events), ["q1", "q2"]);
});
