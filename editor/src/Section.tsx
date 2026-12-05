// Settings panels in sections (the flow, agent and gate properties, the workspace settings, the
// Run tab). A section is a <details> with a banner header; each one remembers if it is open
// (`afs.insp.<id>`), closed the first time unless `defaultOpen`.
//
// `SearchScope` puts a search box on top of a panel. While it has words, it shows only the
// sections and their items (the direct children of a section's body) that have every word — in
// the section's title, the item's text, its placeholders, labels or values — opens them for the
// time of the search (never remembered) and marks the words found (CSS Custom Highlight API: the
// page's DOM is never changed, so React keeps its own). Clearing the search brings every section
// back as it was.
import { createContext, Fragment, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useI18n } from "./i18n";
import { hasAll, hits, searchWords } from "./sectionSearch.ts";

const Searching = createContext(false);
const PROBLEM = ".field-err, input.bad, textarea.bad, select.bad";

export function Sec({ id, title, meta, anchor, defaultOpen = false, children }: {
  id: string; title: string; meta?: ReactNode; anchor?: string; defaultOpen?: boolean; children: ReactNode;
}) {
  const key = `afs.insp.${id}`;
  const { t } = useI18n();
  const searching = useContext(Searching);
  const ref = useRef<HTMLDetailsElement>(null);
  // a problem inside (a field's error) shows on the header, also when the section is closed
  const body = useRef<HTMLDivElement>(null);
  const [problem, setProblem] = useState(false);
  useEffect(() => {
    const el = body.current;
    if (!el) return;
    const check = () => setProblem(!!el.querySelector(PROBLEM));
    check();
    const mo = new MutationObserver(check);
    mo.observe(el, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
    return () => mo.disconnect();
  }, []);
  const [open, setOpen] = useState(() => {
    try { const v = localStorage.getItem(key); return v === null ? defaultOpen : v === "1"; } catch { return defaultOpen; }
  });
  // the search opened or hid it: back as the person left it
  useLayoutEffect(() => { if (!searching && ref.current) ref.current.open = open; }, [searching]);  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <details ref={ref} className={`insp-sec${problem ? " has-problem" : ""}`} data-sec={anchor} open={open} onToggle={(e) => {
      const o = (e.currentTarget as HTMLDetailsElement).open;
      if (searching || o === open) return;
      setOpen(o);
      try { localStorage.setItem(key, o ? "1" : "0"); } catch { /* no storage */ }
    }}>
      <summary className="insp-sec-head">
        <span className="insp-sec-chev" aria-hidden="true" />
        <span className="insp-sec-title">{title}{problem && <>
          <span className="insp-sec-problem" aria-hidden="true"> ⚠</span>
          <span className="sr-only"> — {t("sx.hasProblem")}</span></>}</span>
        {meta && <span className="insp-sec-meta">{typeof meta === "string"  // breaks only between its parts
          ? meta.split(" · ").map((p, i) => <Fragment key={i}>{i > 0 && " · "}<span className="insp-sec-part">{p}</span></Fragment>)
          : meta}</span>}
      </summary>
      <div className="insp-sec-body" ref={body}>{children}</div>
    </details>
  );
}

/** Opens the sections (and other folds) around an element and shows it. */
export function reveal(el: Element | null | undefined, block: ScrollLogicalPosition = "nearest") {
  if (!el) return;
  for (let d = el.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
  el.scrollIntoView({ block });
}

// ---- the search ----

const MISS = "data-sx-miss";
const ranges = new Map<string, Range[]>();  // per search scope: the words found on the page

function paint() {
  const reg = (globalThis.CSS as { highlights?: Map<string, unknown> } | undefined)?.highlights;
  const H = (globalThis as { Highlight?: new (...r: Range[]) => unknown }).Highlight;
  if (!reg || !H) return;  // an older browser: the sections are still filtered and opened
  const all = [...ranges.values()].flat();
  if (all.length) reg.set("afs-search", new H(...all)); else reg.delete("afs-search");
}

/** The text an item is found by: what it shows, its placeholders, labels, titles and values. */
function itemText(el: Element): string {
  const parts = [el.textContent ?? ""];
  for (const x of [el, ...el.querySelectorAll("[placeholder],[aria-label],[title],input,textarea")]) {
    for (const a of ["placeholder", "aria-label", "title"]) { const v = x.getAttribute(a); if (v) parts.push(v); }
    if ((x instanceof HTMLInputElement && x.type !== "checkbox" && x.type !== "radio") || x instanceof HTMLTextAreaElement) parts.push(x.value);
  }
  return parts.join(" ");
}

function mark(el: Element, words: string[], out: Range[]) {
  const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => n.parentElement?.closest(`option, script, style, [${MISS}]`) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
  });
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    for (const [a, b] of hits(n.textContent ?? "", words)) {
      const r = document.createRange();
      r.setStart(n, a); r.setEnd(n, b);
      out.push(r);
    }
  }
}

/** Filters the sections of `root` by the words; returns how many sections have them. Folds opened
 * inside a section for a match are kept in `opened`, to close them again after the search. */
function apply(root: HTMLElement, words: string[], scope: string, opened: Set<HTMLDetailsElement>): number {
  for (const el of root.querySelectorAll(`[${MISS}]`)) el.removeAttribute(MISS);
  const found: Range[] = [];
  let n = 0;
  if (words.length) {
    for (const d of root.querySelectorAll<HTMLDetailsElement>("details.insp-sec")) {
      const head = d.querySelector(":scope > summary");
      const items = [...(d.querySelector(":scope > .insp-sec-body")?.children ?? [])];
      const title = head?.textContent ?? "";
      const rest = words.filter((w) => !hasAll(title, [w]));  // the words the title does not have
      const whole = rest.length === 0;
      let any = whole;
      for (const it of items) {
        if (whole || hasAll(itemText(it), rest)) {
          any = true;
          for (const f of it.querySelectorAll<HTMLDetailsElement>("details:not([open])")) {
            if (words.some((w) => hasAll(itemText(f), [w]))) { f.open = true; opened.add(f); }
          }
        } else it.setAttribute(MISS, "");
      }
      if (!any) { d.setAttribute(MISS, ""); continue; }
      n++;
      d.open = true;
      if (head) mark(head, words, found);
      for (const it of items) if (!it.hasAttribute(MISS)) mark(it, words, found);
    }
  } else {
    for (const f of opened) f.open = false;
    opened.clear();
  }
  if (found.length) ranges.set(scope, found); else ranges.delete(scope);
  paint();
  return n;
}

/** A panel with a settings search on top. `head` stays above the search (a node's name, its
 * buttons); both stay in view while the panel scrolls. */
export function SearchScope({ scope, head, children }: { scope: string; head?: ReactNode; children: ReactNode }) {
  const { t, tn } = useI18n();
  const [q, setQ] = useState("");
  const [found, setFound] = useState(0);
  const [allOpen, setAllOpen] = useState(false);
  const [many, setMany] = useState(false);  // "Open all" only with two sections or more
  const root = useRef<HTMLDivElement>(null);
  const opened = useRef(new Set<HTMLDetailsElement>());
  const words = searchWords(q);
  const active = words.length > 0;
  const key = words.join(" ");
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const ws = searchWords(key);
    const run = () => setFound(apply(el, ws, scope, opened.current));
    run();
    if (!ws.length) return;
    let frame = 0;  // the panel changed (another agent, a field added): search it again
    const mo = new MutationObserver(() => { cancelAnimationFrame(frame); frame = requestAnimationFrame(run); });
    mo.observe(el, { childList: true, subtree: true, characterData: true });
    return () => { mo.disconnect(); cancelAnimationFrame(frame); };
  }, [key, scope]);
  useEffect(() => () => { ranges.delete(scope); paint(); }, [scope]);
  // a section shown by a link or a search stops below the sticky top, not under it
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = top.current, box = root.current;
    if (!el || !box || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => box.style.setProperty("--sx-top", `${el.offsetHeight + 8}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const secs = () => [...(root.current?.querySelectorAll<HTMLDetailsElement>("details.insp-sec") ?? [])];
  const sync = useCallback(() => {
    const ds = secs();
    setAllOpen(ds.length > 0 && ds.every((d) => d.open));
    setMany(ds.length > 1);
  }, []);
  useEffect(() => {
    const el = root.current;
    sync();
    el?.addEventListener("toggle", sync, true);  // toggle does not bubble: caught on the way down
    return () => el?.removeEventListener("toggle", sync, true);
  });
  return (
    <Searching.Provider value={active}>
      <div className="sx-scope" ref={root}>
        <div className="sx-top" ref={top}>
          {head}
          <div className="sx-bar" role="search">
            <input type="search" className="sx-input" value={q} placeholder={t("sx.placeholder")} aria-label={t("sx.label")}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape" && q) { e.preventDefault(); e.stopPropagation(); setQ(""); } }} />
            {many && <button type="button" className="small sx-all" disabled={active}
              onClick={() => { const o = !allOpen; for (const d of secs()) d.open = o; }}>
              {t(allOpen ? "sx.closeAll" : "sx.openAll")}</button>}
          </div>
          <p className="sx-status small" role="status">
            {active ? (found ? tn("sx.found", found) : t("sx.none", { q: q.trim() })) : ""}
            {active && <> · <button type="button" className="link small" onClick={() => setQ("")}>{t("sx.clear")}</button></>}</p>
        </div>
        {children}
      </div>
    </Searching.Provider>
  );
}
