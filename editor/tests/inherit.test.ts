// The model and the skills a level inherits (workspace or studio → flow → agent), and what the
// agents decided by themselves (their questions and assumptions).
import assert from "node:assert/strict";
import { test } from "node:test";
import { en } from "../src/i18n/en.ts";
import type { MessageKey } from "../src/i18n/en.ts";
import { agentModel, aboveWorkspace, flowModel, modelBrief, modelOptions, modelText, modelWords } from "../src/modelSource.ts";
import { agentDecisions, line } from "../src/runLines.ts";
import { alsoOn, countOn, groups, isOn, matching, offAbove, setOn, type SkillInfo } from "../src/skillsState.ts";

const t = (k: MessageKey, v: Record<string, string | number> = {}) =>
  String(en[k]).replace(/\{(\w+)\}/g, (_, n) => String(v[n] ?? ""));
const i18n = { t, tOr: (k: string, d: string) => (k in en ? t(k as MessageKey) : d), tn: (k: string, n: number) => `${n} ${k}` };

test("a model comes from the nearest level that sets one", () => {
  const cat = { default_model: "opus", default_from: "workspace" };
  assert.deepEqual(agentModel(null, null, cat), { name: "opus", from: "workspace" });
  assert.deepEqual(agentModel("inherit", "sonnet", cat), { name: "sonnet", from: "flow" });
  assert.deepEqual(agentModel("haiku", "sonnet", cat), { name: "haiku", from: "agent" });
  assert.deepEqual(flowModel(null, { default_model: null, default_from: null }), { name: null, from: "cli" });
  assert.deepEqual(aboveWorkspace(null, "x"), { name: "x", from: "env" });
  assert.deepEqual(aboveWorkspace("s", "x"), { name: "s", from: "studio" });
});

test("a level says which model it uses and where it comes from", () => {
  assert.equal(modelWords({ name: "opus", from: "agent" }, t, "agent"), "opus");
  const inherited = modelWords({ name: "opus", from: "workspace" }, t, "agent");
  assert.ok(inherited.includes("opus") && inherited !== "opus");
  assert.equal(modelWords({ name: null, from: "cli" }, t, "flow"), en["model.cliDefault"]);
});

test("every level names the exact model, also Claude Code's default and an alias's", () => {
  const cli = { default: "claude-opus-5-5", resolve: { sonnet: "claude-sonnet-5-5", "claude-opus-4-8": "claude-opus-4-8" },
    names: { "claude-opus-4-8": "Opus 4.8" } };
  const cat = { default_model: null, default_from: null, cli_models: cli };
  const m = agentModel(null, null, cat);
  assert.deepEqual(m, { name: "claude-opus-5-5", from: "cli" });
  assert.equal(modelWords(m, t, "agent", cli), "claude-opus-5-5 (from Claude Code)");
  assert.deepEqual(aboveWorkspace(null, null, cli), { name: "claude-opus-5-5", from: "cli" });
  assert.equal(modelText("sonnet", cli), "sonnet → claude-sonnet-5-5");
  assert.equal(modelText("claude-opus-4-8", cli), "claude-opus-4-8");
  assert.equal(modelText("gw/sonnet", cli), "gw/sonnet");  // a provider's model stays as it is
  assert.equal(modelWords({ name: "sonnet", from: "flow" }, t, "agent", cli), "sonnet → claude-sonnet-5-5 (from the flow)");
  assert.deepEqual(modelOptions(["inherit", "sonnet", "claude-opus-4-8", "x"], [], true, cli, "inherits claude-opus-5-5"),
    [{ value: "inherit", label: "inherits claude-opus-5-5" }, { value: "sonnet", label: "→ claude-sonnet-5-5", sep: false },
      // a line between the aliases and the fixed ids
      { value: "claude-opus-4-8", label: "Opus 4.8", sep: true }, { value: "x", label: undefined, sep: false }]);
  assert.equal(modelBrief(m, t, "agent", cli), "claude-opus-5-5 · Claude Code");
  assert.equal(modelBrief({ name: "sonnet", from: "agent" }, t, "agent", cli), "sonnet → claude-sonnet-5-5");
  assert.equal(modelBrief({ name: null, from: "cli" }, t, "flow", {}), en["model.cliDefault"]);
});

const SK: SkillInfo[] = [
  { name: "review", description: "Review code", source: "workspace" },
  { name: "~/notes", description: "My notes", source: "personal" },
  { name: "plugin:tdd", description: "Test first", source: "plugin", plugin: "superpowers" },
  { name: "plugin:plans", description: "Write plans", source: "plugin", plugin: "superpowers" },
];

test("a skill off in a parent is off in the children; turning it on asks the parents", () => {
  const ws = { label: "workspace", off: ["plugin:tdd"] }, flow = { label: "flow", off: ["review"] };
  assert.equal(isOn("plugin:tdd", [], [ws, flow]), false);
  assert.equal(isOn("~/notes", [], [ws, flow]), true);
  assert.equal(isOn("~/notes", ["~/notes"], [ws]), false);
  assert.deepEqual(offAbove("review", [ws, flow]), ["flow"]);
  assert.deepEqual(alsoOn(["plugin:tdd", "review", "~/notes"], [ws, flow]),
    [{ label: "workspace", names: ["plugin:tdd"] }, { label: "flow", names: ["review"] }]);
  assert.equal(countOn(SK, [], [ws, flow]), 2);
});

test("an off list stays sorted, without repeats", () => {
  assert.deepEqual(setOn(["b"], ["a", "b"], false), ["a", "b"]);
  assert.deepEqual(setOn(["a", "b"], ["a"], true), ["b"]);
});

test("skills are grouped by where they come from and found by every word", () => {
  assert.deepEqual(groups(SK).map((g) => [g.key, g.items.length]),
    [["workspace", 1], ["personal", 1], ["plugin:superpowers", 2]]);
  assert.deepEqual(matching(SK, "write PLANS").map((s) => s.name), ["plugin:plans"]);
  assert.equal(matching(SK, "  ").length, 4);
});

test("an agent's question, its answer and its assumption are lines of the log", () => {
  const q = { i: 1, ts: 0, type: "question", id: "q1", agent: "coder", question: "Which colour?" };
  assert.equal(line(q, i18n)!.text, "? asks: Which colour?");
  assert.equal(line(q, i18n, false)!.text, "? coder: asks: Which colour?");
  assert.equal(line({ i: 2, ts: 0, type: "answer", id: "q1", by: "person", answer: "red" }, i18n)!.text, "You answered: red");
  assert.equal(line({ i: 2, ts: 0, type: "answer", id: "q1", by: "agent" }, i18n)!.text, en["run.ev.letDecide"]);
  assert.match(line({ i: 2, ts: 0, type: "answer", id: "q1", by: "nobody", note: "the run was stopped" }, i18n)!.text, /stopped\)$/);
  const a = line({ i: 3, ts: 0, type: "assumption", agent: "coder", decision: "blue", evidence: "a.css:3" }, i18n)!;
  assert.equal(a.text, "decided — blue · evidence: a.css:3");
});

test("the results list what the agents decided and the questions nobody answered", () => {
  const ev = [
    { i: 1, ts: 0, type: "question", id: "q1", agent: "a", question: "x?" },
    { i: 2, ts: 0, type: "answer", id: "q1", by: "nobody" },
    { i: 3, ts: 0, type: "question", id: "q2", agent: "a", question: "y?" },
    { i: 4, ts: 0, type: "answer", id: "q2", by: "person", answer: "yes" },
    { i: 5, ts: 0, type: "assumption", agent: "a", decision: "d", evidence: "e" },
    { i: 6, ts: 0, type: "assumption", agent: "s", decision: "d", evidence: "e", sub: "child" },
  ];
  const d = agentDecisions(ev);
  assert.deepEqual(d.unanswered.map((e) => e.id), ["q1"]);
  assert.deepEqual(d.assumptions.map((e) => e.i), [5]);
});
