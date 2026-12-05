// Arrange: top to bottom, left to right, and left to right in rows no wider than the visible
// canvas (cut only between columns, so parallel steps stay together).
import assert from "node:assert/strict";
import { test } from "node:test";
import { autoLayout, inRows } from "../src/model.ts";
import type { FlowRaw } from "../src/types.ts";

const chain = (n: number, arrange?: FlowRaw["arrange"]): FlowRaw => ({
  name: "f", title: "F", start: "a0", arrange,
  agents: Object.fromEntries(Array.from({ length: n }, (_, i) => [`a${i}`, { description: "", prompt: "" }])),
  edges: Array.from({ length: n - 1 }, (_, i) => ({ from: `a${i}`, to: `a${i + 1}` })),
} as unknown as FlowRaw);
const at = (s: FlowRaw, n: string) => s.layout![n];

test("top to bottom by default, left to right when asked", () => {
  const v = chain(3);
  autoLayout(v);
  assert.ok(at(v, "a0").y < at(v, "a1").y && at(v, "a1").y < at(v, "a2").y);
  const h = chain(3, "horizontal");
  autoLayout(h);
  assert.ok(at(h, "a0").x < at(h, "a1").x && at(h, "a1").x < at(h, "a2").x);
  assert.equal(at(h, "a0").y, at(h, "a2").y);
});

test("rows break at the width, read like lines of text", () => {
  const s = chain(7, "rows");
  autoLayout(s, undefined, "card", 1000);  // 280 px cards: 2 or 3 per row
  const ids = Object.keys(s.agents);
  for (const n of ids) assert.ok(at(s, n).x >= 0 && at(s, n).x + 280 <= 1000, n);
  const rows = [...new Set(ids.map((n) => at(s, n).y))];
  assert.ok(rows.length >= 3);
  const read = [...ids].sort((a, b) => at(s, a).y - at(s, b).y || at(s, a).x - at(s, b).x);
  assert.deepEqual(read, ids);
  assert.equal(at(s, "a0").x, 0);  // every row starts at the left edge
});

test("parallel steps in one column stay together; a column wider than the row is a row alone", () => {
  const size = { w: 100, h: 50 };
  const out = inRows(
    { a: { x: 0, y: 0 }, b: { x: 150, y: -40 }, c: { x: 150, y: 40 }, d: { x: 300, y: 0 } },
    { a: size, b: size, c: size, d: size }, 260);
  assert.equal(out.b.x, out.c.x);  // b and c share their column
  assert.ok(out.b.y < out.c.y);
  assert.ok(out.d.y > out.c.y);  // d goes to the next row
  const wide = inRows({ a: { x: 0, y: 0 }, b: { x: 600, y: 0 } }, { a: { w: 500, h: 50 }, b: size }, 300);
  assert.equal(wide.a.x, 0);
  assert.ok(wide.b.y > 0 && wide.b.x === 0);
});

test("left to right, steps of other heights share their top (straight step links)", () => {
  const s = chain(3, "horizontal");
  (s as unknown as { gates: Record<string, unknown> }).gates = { check: { type: "human" } };
  s.edges!.push({ from: "a2", to: "check" } as never);
  s.agents.a1.inputs = { x: { type: "text" }, y: { type: "text" }, z: { type: "text" } } as never;  // a taller card
  autoLayout(s);
  assert.equal(new Set(["a0", "a1", "a2", "check"].map((n) => at(s, n).y)).size, 1);
});
