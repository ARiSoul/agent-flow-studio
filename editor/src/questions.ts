// Questions in a plan (or any Markdown output) at a human gate: the person answers each one right
// under it, in the output's own window, and the answers go to the gate as one comment.

/** A piece of the Markdown, and the question it ends with (if any). */
export type Part = { md: string; key?: string; question?: string };
/** What the person wrote under a question (`key` keeps questions with the same words apart). */
export type Answers = Record<string, { question: string; answer: string; options?: Record<string, string> }>;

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

const ROW = /^\s*\|\s*(?:\*\*)?([A-H])(?:\*\*)?\s*\|\s*([^|]*?)\s*\|/;  // | A | text | …
const ITEM = /^\s*(?:[-*+]\s+)?(?:\*\*)?\(?([A-H])(?:[).:]|\*\*\s*[—–-]|\s+[—–-])(?:\*\*)?\s+(.+)$/;  // - **A.** text
const MAX_OPTION = 160;

/** The options (letter → its words) of the question that ends part `i`: its indented lines
 * and the next part up to the next question (a table or a list right under the question). */
export function optionsOf(parts: Part[], i: number): Record<string, string> {
  const own = parts[i]?.md.split(/\r?\n/) ?? [];
  const at = own.findIndex((l) => parts[i].question && plain(l) === parts[i].question);
  const next = parts[i + 1]?.md.split(/\r?\n/) ?? [];
  const lines = [...own.slice(at + 1), ...(parts[i + 1]?.question ? next.slice(0, -1) : next)];
  const out: Record<string, string> = {};
  for (const l of lines) {
    const m = ROW.exec(l) ?? ITEM.exec(l);
    if (!m || out[m[1]]) continue;
    // only the bold, code and link marks: "_" in file names and a leading "+" are words here
    const words = m[2].replace(/\*\*|`/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").trim();
    if (words) out[m[1]] = words.length > MAX_OPTION ? `${words.slice(0, MAX_OPTION)}…` : words;
  }
  return out;
}

/** The letters an answer chooses ("A", "A+C", "B, C", "A and B. Bigger, please"), or [] when it
 * does not start with option letters only. */
export function chosenLetters(answer: string): string[] {
  const m = /^\s*([A-H](?:\s*(?:[+,&/]|and|e|y)\s*[A-H])*)(?=\s*(?:$|[.,;:—–(-]))/.exec(answer);
  return m ? [...new Set(m[1].match(/[A-H]/g) ?? [])] : [];
}

/** An answer with the words of the options it chooses, so whoever reads it later (the agent in
 * its next round) knows what each letter meant. */
export function withOptions(answer: string, options: Record<string, string>): string {
  const said = chosenLetters(answer).filter((l) => options[l]).map((l) => `${l} = ${options[l]}`);
  return said.length ? `${answer}\n(${said.join("; ")})` : answer;
}

/** The comment the gate gets: each answered question with its answer (a chosen letter with the
 * words of its option), then the general note. */
export function composeAnswers(answers: Answers, note: string): string {
  const done = Object.entries(answers).filter(([, x]) => x.answer.trim())
    .sort(([a], [b]) => Number(a.split(":")[0]) - Number(b.split(":")[0]));
  const blocks = done.map(([, x]) => `Q: ${x.question}\nA: ${withOptions(x.answer.trim(), x.options ?? {})}`);
  return [blocks.length ? `Answers to the questions:\n\n${blocks.join("\n\n")}` : "", note.trim()]
    .filter(Boolean).join("\n\n");
}

export const answeredCount = (answers: Answers) => Object.values(answers).filter((x) => x.answer.trim()).length;
