import { test } from "node:test";
import assert from "node:assert/strict";
import { failure, relPath } from "../src/ccMove.ts";

test("relPath shows a path from .claude on, with forward slashes", () => {
  assert.equal(relPath("C:\\repo\\app\\.claude\\agents\\a-b.md"), ".claude/agents/a-b.md");
  assert.equal(relPath("/x/y.md"), "/x/y.md");
});

test("failure reads the server's message, a plain text or a validation list", () => {
  assert.deepEqual(failure(409, { detail: { code: "cc.move_exists", msg: "m", paths: ["a"] } }).paths, ["a"]);
  assert.equal(failure(500, { detail: "boom" }).msg, "boom");
  assert.equal(failure(422, { detail: [{ msg: "field required" }] }).msg, "field required");
  assert.equal(failure(422, {}).msg, "HTTP 422");
});
