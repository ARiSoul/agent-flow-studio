import assert from "node:assert/strict";
import { test } from "node:test";
import { timeSplit, type Ev, type Step } from "../src/runSteps.ts";

const step = (events: Ev[], start = 100, end = 400): Step => ({ node: "coder", kind: "agent", level: 0, state: "done",
  start, end, cost: 0, turns: 0, tokens: {}, attempts: [], events, outputs: [], retries: 0 } as unknown as Step);

test("a step's time: its tools, the waits for approval and the model", () => {
  const evs: Ev[] = [
    { type: "tool_result", agent: "coder", tool: "Bash", ms: 60_000, ts: 170 },
    { type: "tool_result", agent: "coder", tool: "Bash", ms: 20_000, ts: 200 },
    { type: "tool_error", agent: "coder", tool: "Read", ms: 1_000, ts: 210 },
    { type: "approval", agent: "coder", id: "a1", ts: 115 },
  ];
  const all = [...evs, { type: "approval_result", id: "a1", ts: 165 }];
  const x = timeSplit(step(evs), all, 0)!;
  assert.equal(x.total, 300);
  assert.equal(x.waited, 50);  // 115 → 165
  assert.equal(x.approvals, 1);
  assert.deepEqual(x.tools.map((t) => [t.tool, t.calls, t.seconds, t.errors]), [["Bash", 2, 30, 0], ["Read", 1, 1, 1]]);
  assert.equal(x.model, 300 - 31 - 50);
});

test("no tools and no waits: nothing to split", () => {
  assert.equal(timeSplit(step([]), [], 0), null);
  assert.equal(timeSplit(step([], 0 as unknown as number), [], 0), null);
});

test("an approval still waiting counts until now", () => {
  const evs: Ev[] = [{ type: "approval", agent: "coder", id: "a1", ts: 150 }];
  const s = { ...step(evs), end: undefined, state: "running" } as unknown as Step;
  const x = timeSplit(s, evs, 250)!;
  assert.equal(x.waited, 100);
  assert.equal(x.model, 50);
});
