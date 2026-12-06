// Edits of a Claude Code flow's view that keep spec and side in step (ccEdit.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { ccDropEdges, ccEdgeSides, ccFreeName, ccMakeCopy, ccNewStep, ccOnOf, ccRemoveStep, ccRenameStep, ccSetOn, ccSetTools, ccToolsOf, ccUseAgent } from "../src/ccEdit.ts";
import { ccMergeAgents, type CCAgentInfo } from "../src/ccFlow.ts";
import type { Doc } from "../src/types.ts";

const step = (agent: string) => ({ agent, reads: [], writes: [], shows: [], note: "" });
const doc = (): Doc => ({
  spec: { version: 1, name: "f", title: "F", start: "a", task: "", gates: { ok: { kind: "human", label: "ok" } },
    agents: {
      a: { description: "A", prompt: "pa", tools: ["workspace.read"] },
      b: { description: "B", prompt: "pb", tools: ["workspace.read", "workspace.bash"] },
      c: { description: "A", prompt: "pa", tools: ["workspace.read"] },
    },
    edges: [{ from: "a", to: "ok", when: "" }, { from: "ok", to: "b", when: "", label: "approve" }, { from: "ok", to: "a", when: "" }],
  } as Doc["spec"],
  prompts: {},
  side: { steps: { a: step("one"), b: step("two"), c: step("one"), ok: { reads: [], writes: [], shows: [], note: "" } },
    order: ["a", "ok", "b", "c"],
    edges: [{ from: "a", to: "ok", on: null, label: "" }, { from: "ok", to: "b", on: "approve", label: "" }],
    inputs: {}, agents_extra_tools: { one: ["WebFetch"], two: [] }, layout_extra: {}, rules: "ok" },
});
const info = (name: string, x: Partial<CCAgentInfo> = {}): CCAgentInfo => ({ name, description: `${name} does`, model: "haiku",
  tools: ["Read", "Grep", "WebSearch"], body: `body of ${name}`, user: false, shadows_user: false, used_by: ["other"], ...x });

test("tools: Claude Code names in and out, the same file in every step that uses it", () => {
  const d = doc();
  assert.deepEqual(ccToolsOf(d, "a"), ["Read", "WebFetch"]);
  ccSetTools(d, "a", ["Read", "Edit", "WebSearch"]);
  assert.deepEqual(d.spec.agents.a.tools, ["workspace.read", "workspace.edit"]);
  assert.deepEqual(d.spec.agents.c.tools, ["workspace.read", "workspace.edit"]);  // the same agent file
  assert.deepEqual(d.spec.agents.b.tools, ["workspace.read", "workspace.bash"]);
  assert.deepEqual(d.side!.agents_extra_tools.one, ["WebSearch"]);
});

test("another agent: its fields, or the fields of a step that already uses it", () => {
  const d = doc();
  ccUseAgent(d, "b", info("three"));
  assert.equal(d.side!.steps.b.agent, "three");
  assert.deepEqual([d.spec.agents.b.description, d.spec.agents.b.prompt, d.spec.agents.b.model], ["three does", "body of three", "haiku"]);
  assert.deepEqual(d.spec.agents.b.tools, ["workspace.read", "workspace.grep"]);
  assert.deepEqual(d.side!.agents_extra_tools.three, ["WebSearch"]);
  d.spec.agents.a.prompt = "edited here";
  ccUseAgent(d, "b", info("one"));
  assert.equal(d.spec.agents.b.prompt, "edited here");
  assert.equal(d.spec.agents.b.model, undefined);
});

test("a copy of a user agent: a new name, editable, the extra tools go with it", () => {
  const d = doc();
  ccUseAgent(d, "b", info("helper", { user: true, tools: [] }));
  assert.equal(d.side!.steps.b.user, true);
  const name = ccFreeName("helper-copy", d, [info("helper-copy")]);
  assert.equal(name, "helper-copy-2");
  ccMakeCopy(d, "b", name);
  assert.equal(d.side!.steps.b.agent, "helper-copy-2");
  assert.equal(d.side!.steps.b.user, false);
  assert.deepEqual(d.spec.agents.b.tools, ["workspace.read", "workspace.glob", "workspace.grep", "workspace.write"]);
  assert.equal(ccFreeName("New_Step", d, []), "new-step");
});

test("on: matched by the link's ends, a label that showed it follows", () => {
  const d = doc();
  assert.deepEqual(ccEdgeSides(d), [0, 1, null]);
  assert.equal(ccOnOf(d, 1), "approve");
  ccSetOn(d, 1, "reply");
  assert.equal(d.side!.edges[1].on, "reply");
  assert.equal(d.spec.edges![1].label, "reply");
  ccSetOn(d, 2, "reply");  // no side entry yet
  assert.equal(ccOnOf(d, 2), "reply");
  assert.equal(d.side!.edges.length, 3);
  d.spec.edges![1].label = "go on";
  ccSetOn(d, 1, null);
  assert.equal(d.spec.edges![1].label, "go on");  // a label of its own stays
});

test("a renamed step keeps its side, links and agent file", () => {
  const d = doc();
  d.spec.agents.z = d.spec.agents.a;
  delete d.spec.agents.a;
  ccRenameStep(d, "a", "z");
  assert.equal(d.side!.steps.z.agent, "one");
  assert.ok(!("a" in d.side!.steps));
  assert.deepEqual(d.side!.order, ["z", "ok", "b", "c"]);
  assert.equal(d.side!.edges[0].from, "z");
});

test("a new step: a new agent file with the default tools; out of a human gate on approve", () => {
  const d = doc();
  d.spec.agents.agent_2 = { description: "x", prompt: "y", tools: [] };
  d.spec.edges!.push({ from: "ok", to: "agent_2", if: 'ok.decision == "approve"', label: "approved" });
  ccNewStep(d, "agent_2", [info("agent-2")]);
  assert.equal(d.side!.steps.agent_2.agent, "agent-2-2");
  assert.deepEqual(d.spec.agents.agent_2.tools, ["workspace.read", "workspace.glob", "workspace.grep", "workspace.write"]);
  const i = d.spec.edges!.length - 1;
  assert.equal(ccOnOf(d, i), "approve");
  assert.equal(d.spec.edges![i].if, undefined);
  assert.equal(d.spec.edges![i].label, "approve");
  assert.ok(d.side!.order.includes("agent_2"));
});

test("a pasted studio step: no provider model, no studio-only fields, a name no agent file has", () => {
  const d = doc();
  d.spec.agents.coder = { description: "C", prompt: "p", tools: ["connections.http_get"], model: "bedrock/claude-x",
    connections: ["api"], autonomy: "auto", inputs: { x: {} }, max_runs: 4 };
  ccNewStep(d, "coder", [], ["sonnet", "opus"], ["coder"]);  // coder.md exists with another name inside
  assert.equal(d.side!.steps.coder.agent, "coder-2");
  const a = d.spec.agents.coder;
  assert.equal(a.model, undefined);
  assert.deepEqual(a.tools, ["workspace.read", "workspace.glob", "workspace.grep", "workspace.write"]);
  assert.equal(a.connections, undefined);
  assert.equal(a.autonomy, undefined);
  assert.equal(a.max_runs, 4);
  d.spec.agents.x = { description: "X", prompt: "", model: "sonnet" };
  ccNewStep(d, "x", [], ["sonnet"]);
  assert.equal(d.spec.agents.x.model, "sonnet");
  assert.equal(ccFreeName("one", d, [], ["one"]), "one-2");
});

test("a deleted step or link takes its side entries with it", () => {
  const d = doc();
  ccRemoveStep(d, "ok");
  assert.ok(!("ok" in d.side!.steps));
  assert.ok(!d.side!.order.includes("ok"));
  assert.equal(d.side!.edges.length, 0);
  const e = doc();
  ccDropEdges(e, new Set([1]));
  assert.deepEqual(e.side!.edges.map((x) => [x.from, x.to]), [["a", "ok"]]);
  ccNewStep(e, "b", []);  // a step with the id of an old one starts clean
  assert.notEqual(e.side!.steps.b.agent, "two");
});

test("after a save, a step switched away and back takes the saved fields, never the ones read at open", () => {
  const read = [info("two", { body: "old prompt", hash: "h-old" }), info("three")];
  const saved = ccMergeAgents(read, [info("two", { body: "saved prompt", hash: "h-new" }), info("brand-new")]);
  assert.deepEqual(saved.map((a) => [a.name, a.hash]), [["two", "h-new"], ["three", undefined], ["brand-new", undefined]]);
  assert.deepEqual(ccMergeAgents(read, undefined), read);
  const d = doc();
  ccUseAgent(d, "b", saved[1]);  // b used "two": switch away…
  ccUseAgent(d, "b", saved.find((a) => a.name === "two")!);  // …and back
  assert.equal(d.spec.agents.b.prompt, "saved prompt");
});
