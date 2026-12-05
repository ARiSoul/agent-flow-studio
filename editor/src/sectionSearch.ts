// The search of a settings panel, in pure parts: words are compared without case or accents
// ("execucao" finds "Execução"), and every word must be found (in the section's title or the item).

/** Lower case, without accents: one character of text gives one character here (or none). */
export function fold(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** The words of a search (empty: no search). */
export function searchWords(q: string): string[] {
  return fold(q).split(/\s+/).filter(Boolean);
}

/** Every word is in the text. */
export function hasAll(text: string, words: string[]): boolean {
  const f = fold(text);
  return words.every((w) => f.includes(w));
}

/** Where the words are in `text`: [start, end) offsets in the text itself (not the folded one),
 * so they can mark the page's text. */
export function hits(text: string, words: string[]): [number, number][] {
  if (!words.length || !text) return [];
  let f = "";
  const at: number[] = [];  // f[k] comes from text[at[k]]
  for (let i = 0; i < text.length; i++) {
    const c = fold(text[i]);
    for (let j = 0; j < c.length; j++) { f += c[j]; at.push(i); }
  }
  const out: [number, number][] = [];
  for (const w of words) {
    for (let k = f.indexOf(w); k >= 0; k = f.indexOf(w, k + w.length)) out.push([at[k], at[k + w.length - 1] + 1]);
  }
  return out.sort((a, b) => a[0] - b[0]);
}
