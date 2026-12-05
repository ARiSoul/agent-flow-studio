// A combo field (ComboInput): the list shows every option when it opens, even with a value in
// the field (a native <datalist> shows only the matching ones); typing filters it.
import assert from "node:assert/strict";
import { test } from "node:test";
import { comboShown } from "../src/comboShown.ts";
import { modelOptions } from "../src/modelSource.ts";

const opts = modelOptions(["inherit", "fable", "opus", "sonnet", "haiku", "corp/claude-opus-5-5"],
  [{ name: "corp", title: "Corp gateway", kind: "gateway" }], true);

test("the list shows every option when it opens, even with a value in the field", () => {
  assert.equal(comboShown(opts, "opus", false).length, 6);
});

test("typing filters by every word, in the value or its label", () => {
  assert.deepEqual(comboShown(opts, "opus", true).map((o) => o.value), ["opus", "corp/claude-opus-5-5"]);
  assert.deepEqual(comboShown(opts, "gateway opus", true).map((o) => o.value), ["corp/claude-opus-5-5"]);
  assert.equal(comboShown(opts, "  ", true).length, 6);
});

test("model options say the provider and keep inherit only for an agent", () => {
  assert.equal(opts.find((o) => o.value.startsWith("corp/"))?.label, "Corp gateway · gateway");
  assert.deepEqual(modelOptions(["inherit", "fable"]).map((o) => o.value), ["fable"]);
});
