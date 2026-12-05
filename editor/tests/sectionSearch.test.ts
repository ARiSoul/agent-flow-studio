// The settings search: no case, no accents, every word; and where the words are in the text.
import assert from "node:assert/strict";
import { test } from "node:test";
import { fold, hasAll, hits, searchWords } from "../src/sectionSearch.ts";

test("words are compared without case or accents", () => {
  assert.equal(fold("Execução"), "execucao");
  assert.deepEqual(searchWords("  Motor  EXECUÇÃO "), ["motor", "execucao"]);
  assert.ok(hasAll("Definições de execução", searchWords("execucao defini")));
  assert.ok(!hasAll("Definições de execução", searchWords("execucao modelo")));
});

test("hits are offsets in the text itself, even with accents before them", () => {
  const text = "Ação · Modelo";
  const [[a, b]] = hits(text, searchWords("modelo"));
  assert.equal(text.slice(a, b), "Modelo");
  assert.deepEqual(hits("Ação", ["acao"]), [[0, 4]]);
  assert.deepEqual(hits("abc", []), []);
});
