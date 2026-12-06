// Answering a plan's questions under each one (questions.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { answeredCount, chosenLetters, composeAnswers, optionsOf, plain, splitQuestions, withOptions } from "../src/questions.ts";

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

const round = [
  "## Questions",
  "### 1. Bee Guard: Striker or Bulwark?",
  "Guard today: +10 health.",
  "",
  "| Option | What it is | Pros |",
  "|---|---|---|",
  "| A | Guard = Striker (sting cap, bracers) | its text is about hitting |",
  "| **B** | Guard = **Bulwark** (cigar, plates) | it stands at the door |",
  "",
  "**Recommendation: A.**",
  "",
  "2. Where does the team piece sit?",
  "   - **A.** A fixed place per archetype",
  "   - B) The same place for every class",
  "   - **C** — Free per species",
  "3. Anything else?",
].join("\n");

test("finds the options of each question: a table under it or its indented list", () => {
  const parts = splitQuestions(round);
  const at = (q: string) => parts.findIndex((p) => p.question?.startsWith(q));
  assert.deepEqual(optionsOf(parts, at("1.")), { A: "Guard = Striker (sting cap, bracers)", B: "Guard = Bulwark (cigar, plates)" });
  assert.deepEqual(optionsOf(parts, at("Where")),
    { A: "A fixed place per archetype", B: "The same place for every class", C: "Free per species" });
  assert.deepEqual(optionsOf(parts, at("Anything")), {});
});

test("an answer by letters carries the words of the options it chooses", () => {
  assert.deepEqual(chosenLetters("A+C"), ["A", "C"]);
  assert.deepEqual(chosenLetters("B, C. Bigger, please"), ["B", "C"]);
  assert.deepEqual(chosenLetters("A and B"), ["A", "B"]);
  assert.deepEqual(chosenLetters("A good idea"), []);  // words, not a letter
  assert.deepEqual(chosenLetters("Bulwark"), []);
  const opts = { A: "fixed place", C: "free" };
  assert.equal(withOptions("A+C", opts), "A+C\n(A = fixed place; C = free)");
  assert.equal(withOptions("B", opts), "B");  // a letter it does not know: as it is
  const c = composeAnswers({ "0:Where?": { question: "Where?", answer: "A", options: opts } }, "");
  assert.equal(c, "Answers to the questions:\n\nQ: Where?\nA: A\n(A = fixed place)");
});
