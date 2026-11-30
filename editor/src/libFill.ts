// "Fill the form" in the Agent library window: where a proposal goes, and whether the form holds
// edits the person typed since the last fill (only those need the "Discard your changes?" question,
// so refining by talking never asks).

export type FillPlan = { kind: "same" } | { kind: "new" } | { kind: "other"; id: string };

/** `same` = the open agent (or the open new form with that id); `other` = another existing agent
 * (the window opens it; Save replaces it); `new` = a new form. */
export function fillPlan(proposalId: string, selected: string | null, libraryIds: string[],
  newFormId?: string | null): FillPlan {
  if (proposalId === selected || (selected === null && newFormId === proposalId)) return { kind: "same" };
  if (libraryIds.includes(proposalId)) return { kind: "other", id: proposalId };
  return { kind: "new" };
}

/** The form differs from what the last fill put there (or, with no fill yet, from the saved form). */
export function handEdited(form: unknown, lastFill: string | null, base: string): boolean {
  return JSON.stringify(form) !== (lastFill ?? base);
}

type Shape = { tools?: string[] | null; inputs?: Record<string, unknown> | null; outputs?: Record<string, unknown> | null };
export type Changes = { tools: string[]; inputs: string[]; outputs: string[]; prompt: boolean };

/** What a proposal that replaces a saved agent adds (+name) and removes (−name), and whether the
 * prompt changes: the person sees what they would lose before they fill and save. */
export function changesOf(old: Shape, oldPrompt: string, next: Shape, nextPrompt: string): Changes {
  const diff = (a: string[], b: string[]) => [
    ...b.filter((x) => !a.includes(x)).map((x) => `+${x}`), ...a.filter((x) => !b.includes(x)).map((x) => `−${x}`)];
  return {
    tools: diff(old.tools ?? [], next.tools ?? []),
    inputs: diff(Object.keys(old.inputs ?? {}), Object.keys(next.inputs ?? {})),
    outputs: diff(Object.keys(old.outputs ?? {}), Object.keys(next.outputs ?? {})),
    prompt: oldPrompt.trim() !== nextPrompt.trim(),
  };
}
