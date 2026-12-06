// The files an output names, the order of a gate's outputs, and file names in a text (runFiles.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { filesOf, kindOf, orderGate, placeOf, plainLine, splitFileNames } from "../src/runFiles.ts";

const svg = { name: "a.svg", path: "files/d/a.svg", size: 10 };
const pdf = { name: "b.pdf", path: "files/d/b.pdf", size: 20 };

test("an output's files: one, a list, or none", () => {
  assert.deepEqual(filesOf(svg), [svg]);
  assert.deepEqual(filesOf([svg, pdf]), [svg, pdf]);
  assert.deepEqual(filesOf({ path: "files/d/c.png" }), [{ name: "c.png", path: "files/d/c.png", size: undefined }]);
  assert.deepEqual(filesOf([svg, "text"]), []);  // a list of other things is not files
  assert.deepEqual(filesOf("files/d/a.svg"), []);
  assert.deepEqual(filesOf({ status: "ok" }), []);
  assert.deepEqual(filesOf([]), []);
});

test("the kind of a file comes from its name; SVG is an image", () => {
  assert.equal(kindOf("x/a.SVG"), "image");
  assert.equal(kindOf("x/a.webp"), "image");
  assert.equal(kindOf("x/a.mp4"), "video");
  assert.equal(kindOf("x/a.md"), "text");
  assert.equal(kindOf("x/a.pdf"), "other");
});

test("a gate's outputs: questions first, then files, then text; data folded", () => {
  const q = "# Questions\n\n1. Which palette do you want?\n";
  const outs = [
    { id: "status", place: placeOf("choice", "needs_answers") },
    { id: "guide", place: placeOf("markdown", "# Guide\nThe classes.") },
    { id: "data", place: placeOf("json", { a: 1 }) },
    { id: "mockups", place: placeOf("file", [svg, pdf]) },
    { id: "questions", place: placeOf("markdown", q) },
  ];
  const { main, other } = orderGate(outs);
  assert.deepEqual(main.map((o) => o.id), ["questions", "mockups", "guide"]);
  assert.deepEqual(other.map((o) => o.id), ["status", "data"]);
});

test("when every output is data, none is folded away", () => {
  const { main, other } = orderGate([{ id: "x", place: placeOf("json", [1]) }, { id: "y", place: placeOf("number", 3) }]);
  assert.deepEqual(main.map((o) => o.id), ["x", "y"]);
  assert.deepEqual(other, []);
});

test("file names in a text, as whole words only", () => {
  const names = ["guide_a.svg", "files/d/guide_a.svg", "a.svg"];
  assert.deepEqual(splitFileNames("see guide_a.svg, then a.svg.", names),
    ["see ", { name: "guide_a.svg" }, ", then ", { name: "a.svg" }, "."]);
  assert.deepEqual(splitFileNames("the path files/d/guide_a.svg here", names),
    ["the path ", { name: "files/d/guide_a.svg" }, " here"]);
  assert.deepEqual(splitFileNames("data.svg and a.svgz", names), ["data.svg and a.svgz"]);
  assert.deepEqual(splitFileNames("(a.svg)", names), ["(", { name: "a.svg" }, ")"]);
  assert.deepEqual(splitFileNames("no names", []), ["no names"]);
});

test("a Markdown preview line has no marks", () => {
  assert.equal(plainLine("> **DRAFT**\n\n# Guide (draft 1)\n- see [the map](x.md) and `a.svg`"),
    "DRAFT Guide (draft 1) see the map and a.svg");
  assert.equal(plainLine("abcdef", 3), "abc…");
});
