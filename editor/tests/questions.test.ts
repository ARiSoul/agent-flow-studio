// Answering a plan's questions under each one (questions.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { answeredCount, composeAnswers, plain, splitQuestions } from "../src/questions.ts";

const plan = [
  "# Plan",
  "Change the mapper.",
  "",
  "## Open questions",
  "1. Should we keep the old **AutoMapper** profile?",
  "   - option a: keep it",
  "   - option b: remove it",
  "2. Which branch is the base?",
  "",
  "```",
  "is this code? not a question?",
  "```",
  "Last words.",
].join("\n");

test("splits after each question, keeps its options, ignores code", () => {
  const parts = splitQuestions(plan);
  const qs = parts.filter((p) => p.question).map((p) => p.question);
  assert.deepEqual(qs, ["Should we keep the old AutoMapper profile?", "Which branch is the base?"]);
  assert.ok(parts[0].md.includes("option b: remove it"));  // the options stay with their question
  assert.ok(parts.at(-1)!.md.includes("Last words."));
  assert.equal(parts.map((p) => p.md).join("\n"), plan);  // nothing lost, nothing added
});

test("a question with a link or a closing parenthesis", () => {
  assert.equal(splitQuestions("- Use [the new API](http://x)?").length, 1);
  assert.equal(splitQuestions("(is it needed?)")[0].question, "(is it needed?)");
  assert.equal(plain("### **Why** not?"), "Why not?");
});

test("the comment lists the answered questions in order, then the note", () => {
  const parts = splitQuestions(plan).filter((p) => p.question);
  const answers = {
    [parts[1].key!]: { question: parts[1].question!, answer: "main" },
    [parts[0].key!]: { question: parts[0].question!, answer: " No, remove it " },
  };
  assert.equal(answeredCount(answers), 2);
  assert.equal(composeAnswers(answers, "Go ahead."),
    "Answers to the questions:\n\nQ: Should we keep the old AutoMapper profile?\nA: No, remove it\n\n"
    + "Q: Which branch is the base?\nA: main\n\nGo ahead.");
  assert.equal(composeAnswers({}, " only a note "), "only a note");
  assert.equal(composeAnswers({ [parts[0].key!]: { question: "x?", answer: "  " } }, ""), "");
});
