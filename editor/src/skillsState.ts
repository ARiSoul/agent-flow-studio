// Skills on and off by level: the top (the workspace, or the studio for its own workspace), the
// flow, the agent. A skill is on unless this level or a level above turns it off. Pure functions
// (tested with `npm test`); SkillsList.tsx draws them.

export type SkillSource = "workspace" | "root" | "personal" | "plugin" | "app";
export type SkillInfo = { name: string; description: string; source: SkillSource; plugin?: string; root?: string | null };
/** A level above this one: what it calls itself in messages, and its off list. */
export type Parent = { label: string; off: string[] };

/** The levels above that turn a skill off (their labels, from the top). */
export function offAbove(name: string, parents: Parent[]): string[] {
  return parents.filter((p) => p.off.includes(name)).map((p) => p.label);
}

export function isOn(name: string, off: string[], parents: Parent[]): boolean {
  return !off.includes(name) && offAbove(name, parents).length === 0;
}

/** This level's off list with `names` turned on or off (sorted, no repeats). */
export function setOn(off: string[], names: string[], on: boolean): string[] {
  const s = new Set(off);
  for (const n of names) { if (on) s.delete(n); else s.add(n); }
  return [...s].sort();
}

/** Which levels above must turn some of `names` on too: {label → the names off there}. */
export function alsoOn(names: string[], parents: Parent[]): { label: string; names: string[] }[] {
  return parents.map((p) => ({ label: p.label, names: names.filter((n) => p.off.includes(n)) }))
    .filter((x) => x.names.length > 0);
}

/** The group a skill is listed in: its workspace, a repository, the person's, a plugin. */
export function groupKey(s: SkillInfo): string {
  if (s.source === "root") return `root:${s.root ?? s.name.split("/")[0]}`;
  if (s.source === "plugin" || s.source === "app") return `${s.source}:${s.plugin ?? s.name.split(":")[0]}`;
  return s.source;
}

export type Group = { key: string; kind: SkillSource; name: string; items: SkillInfo[] };

/** The skills in groups, in the order they come (the workspace's first, then the machine's). */
export function groups(skills: SkillInfo[]): Group[] {
  const out = new Map<string, Group>();
  for (const s of skills) {
    const key = groupKey(s);
    if (!out.has(key)) out.set(key, { key, kind: s.source, name: key.includes(":") ? key.slice(key.indexOf(":") + 1) : "", items: [] });
    out.get(key)!.items.push(s);
  }
  return [...out.values()];
}

/** The skills whose name or description has every word typed. */
export function matching(skills: SkillInfo[], q: string): SkillInfo[] {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return skills;
  return skills.filter((s) => { const hay = `${s.name} ${s.description}`.toLowerCase(); return words.every((w) => hay.includes(w)); });
}

/** How many of these skills are on at this level. */
export function countOn(skills: SkillInfo[], off: string[], parents: Parent[]): number {
  return skills.filter((s) => isOn(s.name, off, parents)).length;
}
