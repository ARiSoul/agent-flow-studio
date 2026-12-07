// Claude Code flows in the editor: what a disk change does, the merged flow list, the problems as
// a validation, the selection after a reload and the diff of the owned parts (ccFlow.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { ccChangedParts, ccDirtyConflict, ccKeepSelection, ccMergeBase, ccParts, ccPollDecision, ccPollFresh, ccValidation, mergeFlows, unifiedDiff } from "../src/ccFlow.ts";
import { diffLines } from "../src/diffLines.ts";
import type { Doc } from "../src/types.ts";

test("a disk change: nothing, a silent reload, or ask the person", () => {
  assert.equal(ccDirtyConflict(false, "a", "a"), "none");
  assert.equal(ccDirtyConflict(false, "a", "b"), "reload");
  assert.equal(ccDirtyConflict(true, "a", "b"), "ask");
  assert.equal(ccDirtyConflict(true, "a", "a"), "none");  // own edits, the disk did not change
});

test("the flow list: studio flows first, Claude Code flows tagged, a second name marked", () => {
  const got = mergeFlows(
    [{ name: "a", title: "A", valid: true }],
    [{ name: "b", title: "B", valid: true, root: "app", kind: "claude-code" },
      { name: "a", title: "A2", valid: false, root: "app", kind: "claude-code" }]);
  assert.deepEqual(got.map((f) => [f.name, f.kind, !!f.clash]),
    [["a", "studio", false], ["b", "claude-code", false], ["a", "claude-code", true]]);
});

test("the server's problems as a validation", () => {
  assert.deepEqual(ccValidation([]), { ok: true, errors: [] });
  const v = ccValidation([{ code: "cc.edge_step", msg: "x", params: { step: "s" }, nodes: ["s"] }]);
  assert.equal(v.ok, false);
  assert.deepEqual(v.errors[0], { loc: "", code: "cc.edge_step", msg: "x", params: { step: "s" }, nodes: ["s"] });
});

const doc = (agents: Record<string, string>, extra: Partial<Doc["spec"]> = {}): Doc => ({
  spec: { version: 1, name: "f", title: "F", start: "a", task: "", agents: Object.fromEntries(
    Object.entries(agents).map(([k, p]) => [k, { description: k, prompt: p, tools: ["workspace.read"] }])),
  gates: {}, edges: [{ from: "a", to: "b", when: "" }], ...extra } as Doc["spec"],
  prompts: {},
  side: { steps: { a: { agent: "f-a", reads: [], writes: ["out.md"], shows: [], note: "" } }, order: ["a", "b"],
    edges: [{ from: "a", to: "b", on: null, label: "" }], inputs: {}, agents_extra_tools: {}, layout_extra: {}, rules: "ok" },
});

test("the selection after a reload: kept while its node or link is still there", () => {
  const d = doc({ a: "x", b: "y" });
  assert.deepEqual(ccKeepSelection({ kind: "node", id: "a" }, d.spec), { kind: "node", id: "a" });
  assert.equal(ccKeepSelection({ kind: "node", id: "gone" }, d.spec), null);
  assert.deepEqual(ccKeepSelection({ kind: "edge", index: 0 }, d.spec), { kind: "edge", index: 0 });
  assert.equal(ccKeepSelection({ kind: "edge", index: 3 }, d.spec), null);
  assert.equal(ccKeepSelection(null, d.spec), null);
});

test("the owned parts: one text per step and one for the flow; positions are not a part", () => {
  const p = ccParts(doc({ a: "line 1\nline 2", b: "y" }));
  assert.deepEqual(Object.keys(p), ["flow", "a", "b"]);
  assert.match(p.a, /writes: out\.md/);
  assert.match(p.a, /line 2/);
  const moved = doc({ a: "line 1\nline 2", b: "y" }, { layout: { a: { x: 9, y: 9 } } });
  assert.deepEqual(ccChangedParts(doc({ a: "line 1\nline 2", b: "y" }), moved), []);
  assert.deepEqual(ccChangedParts(doc({ a: "line 1", b: "y" }), doc({ a: "line 1\nline 2", b: "y" })), ["a"]);
  assert.deepEqual(ccChangedParts(doc({ a: "x" }), doc({ a: "x", b: "y" })), ["flow", "b"]);
  assert.deepEqual(ccChangedParts(doc({ a: "l1\nl2" }), doc({ a: "l1\r\nl2" })), []);  // line endings only
});

test("a unified diff that diffLines reads: removed lines are mine, added lines are the disk's", () => {
  const lines = diffLines(unifiedDiff("one\ntwo\nthree", "one\n2\nthree\nfour"));
  assert.deepEqual(lines.filter((l) => l.kind !== "hunk").map((l) => [l.kind, l.text]),
    [["same", "one"], ["del", "two"], ["add", "2"], ["same", "three"], ["add", "four"]]);
  assert.equal(unifiedDiff("same", "same"), "");
});

test("a poll: the stamp asked about is skipped only while there are edits here", () => {
  assert.equal(ccPollDecision(false, "a", "a", ""), "none");
  assert.equal(ccPollDecision(true, "a", "b", ""), "ask");
  assert.equal(ccPollDecision(true, "a", "b", "b"), "none");  // asked already (Escape): not every tick
  assert.equal(ccPollDecision(false, "a", "b", "b"), "reload");  // undone back to clean: reload it
});

test("a poll result applies only to the same open flow with no save since the tick began", () => {
  const tick = { name: "f", saves: 2 };
  const now = { name: "f", current: "f", saves: 2, saving: false };
  assert.equal(ccPollFresh(tick, now), true);
  assert.equal(ccPollFresh(tick, { ...now, saves: 3 }), false);  // a save started and ended meanwhile
  assert.equal(ccPollFresh(tick, { ...now, saving: true }), false);
  assert.equal(ccPollFresh(tick, { ...now, current: "g" }), false);  // another flow is open now
  assert.equal(ccPollFresh(tick, { ...now, name: null }), false);  // the flow was closed
});

test("after a save, only the agent files it wrote take a new hash", () => {
  const before = { helper: "h-read", coder: "c-read" };
  assert.deepEqual(ccMergeBase(before, { coder: "c-new" }), { helper: "h-read", coder: "c-new" });
  assert.deepEqual(ccMergeBase(before, undefined), before);
  assert.deepEqual(before, { helper: "h-read", coder: "c-read" });
});
