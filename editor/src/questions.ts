// Questions in a plan (or any Markdown output) at a human gate: the person answers each one right
// under it, in the output's own window, and the answers go to the gate as one comment.

/** A piece of the Markdown, and the question it ends with (if any). */
export type Part = { md: string; key?: string; question?: string };
/** What the person wrote under a question (`key` keeps questions with the same words apart). */
export type Answers = Record<string, { question: string; answer: string }>;

const FENCE = /^\s*(```|~~~)/;
const MARKS = /^\s*(?:[-*+]|\d+[.)]|#{1,6})\s+/;  // a list item or a heading

/** The words of a line without the list mark, heading mark or emphasis. */
export function plain(line: string): string {
  return line.replace(MARKS, "").replace(/[*_`]/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").trim();
}

const indent = (l: string) => l.length - l.trimStart().length;

/** Splits Markdown after each line that asks something (ends with "?"), outside code blocks. A
 * question that is a list item keeps its more-indented lines (its options) in the same part. */
export function splitQuestions(md: string): Part[] {
  const lines = md.split(/\r?\n/);
  const parts: Part[] = [];
  let buf: string[] = [];
  let fenced = false;
  let n = 0;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (FENCE.test(line)) fenced = !fenced;
    buf.push(line);
    const words = plain(line);
    if (fenced || !/\?\s*$/.test(words.replace(/[)\]]+$/, ""))) continue;
    const at = indent(line);
    while (i + 1 < lines.length && lines[i + 1].trim() && indent(lines[i + 1]) > at) buf.push(lines[++i]);
    parts.push({ md: buf.join("\n"), key: `${n++}:${words}`, question: words });
    buf = [];
  }
  if (buf.some((l) => l.trim())) parts.push({ md: buf.join("\n") });
  return parts;
}

/** The comment the gate gets: each answered question with its answer, then the general note. */
export function composeAnswers(answers: Answers, note: string): string {
  const done = Object.entries(answers).filter(([, x]) => x.answer.trim())
    .sort(([a], [b]) => Number(a.split(":")[0]) - Number(b.split(":")[0]));
  const blocks = done.map(([, x]) => `Q: ${x.question}\nA: ${x.answer.trim()}`);
  return [blocks.length ? `Answers to the questions:\n\n${blocks.join("\n\n")}` : "", note.trim()]
    .filter(Boolean).join("\n\n");
}

export const answeredCount = (answers: Answers) => Object.values(answers).filter((x) => x.answer.trim()).length;
