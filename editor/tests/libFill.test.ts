// Unit tests of "Fill the form" in the Agent library window (node --test).
import assert from "node:assert/strict";
import { test } from "node:test";
import { changesOf, fillPlan, handEdited } from "../src/libFill.ts";

test("a proposal for the open agent fills its form", () => {
  assert.deepEqual(fillPlan("a", "a", ["a"]), { kind: "same" });
});

test("a proposal for another existing agent opens that agent", () => {
  assert.deepEqual(fillPlan("b", "a", ["a", "b"]), { kind: "other", id: "b" });
});

test("a proposal with a new id opens a new form", () => {
  assert.deepEqual(fillPlan("c", null, ["a"]), { kind: "new" });
  assert.deepEqual(fillPlan("c", "a", ["a"]), { kind: "new" });
});

test("a new form with the proposal's id is the same form", () => {
  assert.deepEqual(fillPlan("c", null, ["a"], "c"), { kind: "same" });
});

test("hand edits are what changed since the last fill, or since the saved form", () => {
  const f = { id: "a", prompt: "p" };
  assert.equal(handEdited(f, JSON.stringify(f), "x"), false);
  assert.equal(handEdited({ ...f, prompt: "typed" }, JSON.stringify(f), "x"), true);
  assert.equal(handEdited(f, null, JSON.stringify(f)), false);
  assert.equal(handEdited({ ...f, prompt: "typed" }, null, JSON.stringify(f)), true);
  assert.equal(handEdited(null, null, "null"), false);
});

test("a replacing proposal says what it adds and removes", () => {
  const old = { tools: ["workspace.read", "workspace.grep"], inputs: { diff: {}, focus: {} }, outputs: { report: {} } };
  const next = { tools: ["workspace.read"], inputs: { change: {}, focus: {} }, outputs: { report: {} } };
  assert.deepEqual(changesOf(old, "Old prompt.", next, "New prompt."), {
    tools: ["−workspace.grep"], inputs: ["+change", "−diff"], outputs: [], prompt: true });
  assert.deepEqual(changesOf(old, "Same. ", old, "Same."), { tools: [], inputs: [], outputs: [], prompt: false });
});
