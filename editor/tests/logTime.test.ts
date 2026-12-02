import assert from "node:assert/strict";
import { test } from "node:test";
import { logOffset, timeWidth } from "../src/runLines.ts";

test("a log line's time stays short: seconds, m:ss, h:mm:ss", () => {
  assert.equal(logOffset(0), "0.0 s");
  assert.equal(logOffset(4.2), "4.2 s");
  assert.equal(logOffset(42), "42 s");
  assert.equal(logOffset(303), "5:03");
  assert.equal(logOffset(3903), "1:05:03");
  assert.equal(logOffset(8 * 3600 + 7), "8:00:07");
});

test("the time column fits the longest time shown", () => {
  assert.equal(timeWidth(["+0.0 s"]), 7);
  assert.equal(timeWidth(["+0.0 s", "+12:05:03"]), 10);
  assert.equal(timeWidth(["05:54:56 PM"]), 12);  // the clock time
});
