// A random id for this editor tab (kept while the tab lives). The server records it with each
// write approval and gate decision (decisions.jsonl), so a decision says which tab made it.
export const TAB: string = (() => {
  try {
    const old = sessionStorage.getItem("afs.tab");
    if (old) return old;
    const id = crypto.randomUUID().replace(/-/g, "").slice(0, 16);
    sessionStorage.setItem("afs.tab", id);
    return id;
  } catch { return "no-storage"; }  // no sessionStorage (tests, a locked-down browser)
})();
