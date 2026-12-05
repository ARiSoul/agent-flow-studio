// The skills of a level, loaded once and shared by every panel that shows them (the flow's and the
// agent's panels, the workspace settings, the Studio window). `setTopOff` saves the top level's
// off list at once (the workspace's, or the studio's for its own workspace).
import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { SkillsOut } from "./types";

type Store = { data: SkillsOut | null; error: string | null; loading: Promise<void> | null; subs: Set<() => void> };
const stores = new Map<string, Store>();

function store(level: string): Store {
  let s = stores.get(level);
  if (!s) { s = { data: null, error: null, loading: null, subs: new Set() }; stores.set(level, s); }
  return s;
}

function tell(s: Store) { for (const f of s.subs) f(); }

function load(level: string, force = false): Promise<void> {
  const s = store(level);
  if (s.loading && !force) return s.loading;
  s.loading = api.skills(level).then((d) => { s.data = d; s.error = null; })
    .catch((e) => { s.error = String(e); }).finally(() => { s.loading = null; tell(s); });
  return s.loading;
}

/** Forget every loaded list (another workspace was opened, or a top level changed elsewhere). */
export function reloadSkills() {
  for (const [level, s] of stores) if (s.subs.size) load(level, true); else stores.delete(level);
}

export function useSkills(level = "") {
  const s = store(level);
  const [, bump] = useState(0);
  useEffect(() => {
    const f = () => bump((n) => n + 1);
    s.subs.add(f);
    if (!s.data && !s.loading) load(level);
    return () => { s.subs.delete(f); };
  }, [s, level]);
  /** Saves the top level's off list (the workspace's or the studio's). Every list with the same
   * top shows the change at once; a failed save loads them again (the change goes back). */
  const setTopOff = useCallback(async (off: string[]) => {
    const top = s.data?.top;
    if (!top) return;
    for (const x of stores.values()) {
      if (x.data && x.data.top.level === top.level && x.data.top.name === top.name) {
        x.data = { ...x.data, top: { ...x.data.top, off } };
        tell(x);
      }
    }
    try {
      if (top.level === "studio") await api.saveStudioSettings({ skills_off: off });
      else await api.updateWorkspace(top.name, { skills_off: off });
    } finally { reloadSkills(); }
  }, [s]);
  const refresh = useCallback(async () => {
    const d = await api.refreshSkills(level);
    s.data = d; tell(s);
    reloadSkills();
    return d.refresh;
  }, [s, level]);
  return { data: s.data, error: s.error, setTopOff, refresh };
}
