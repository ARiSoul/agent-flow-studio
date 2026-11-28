/** The editor's keyboard shortcuts (Ctrl+S, Ctrl+Enter, undo/redo, panels, node copy/paste/
 * duplicate/rename) and the browser's "leave page?" warning with unsaved changes. Nothing acts
 * while a window (.modal-shell) is open: its own keys only. */
import { useEffect, type MutableRefObject } from "react";
import type { MenuState } from "../ContextMenu";
import type { Selection } from "../types";
import type { Clip, Panel } from "./shared";

export function useShortcuts(c: {
  save: () => unknown; undo: () => void; redo: () => void; togglePanel: (p: Panel, show?: boolean) => void;
  runFlowRef: MutableRefObject<() => void>; sel: Selection; menu: MenuState | null; clip: MutableRefObject<Clip | null>;
  dirty: boolean; copyNode: (id: string) => unknown; pasteNode: () => unknown; duplicateNode: (id: string) => unknown;
  renameDialog: (id: string) => unknown;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector(".modal-shell")) return;  // a window is open: its keys only
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key === "s") { e.preventDefault(); c.save(); }
      if (mod && e.key === "Enter" && !(e.target as HTMLElement)?.closest?.("input,textarea,select,.dialog-layer,.ctx-menu,.modal,.right")) {
        e.preventDefault(); c.runFlowRef.current();
      }
      const inField = (e.target as HTMLElement)?.closest("input,textarea,select");
      if (mod && e.key === "z" && !inField) { e.preventDefault(); if (e.shiftKey) c.redo(); else c.undo(); }
      if (mod && e.key === "y" && !inField) { e.preventDefault(); c.redo(); }
      // panels, as in VS Code: Ctrl+B palette, Ctrl+Alt+B right panel, Ctrl+J bottom panel
      // (physical keys: with Ctrl+Alt = AltGr, e.key changes on many keyboard layouts)
      if (mod && !e.shiftKey && e.code === "KeyB") { e.preventDefault(); c.togglePanel(e.altKey ? "insp" : "pal"); }
      if (mod && !e.shiftKey && !e.altKey && e.code === "KeyJ") { e.preventDefault(); c.togglePanel("bottom"); }
      // node shortcuts: only on the canvas selection, never while typing or in a dialog/menu
      const busy = inField || (e.target as HTMLElement)?.closest?.(".dialog-layer,.ctx-menu,.modal");
      const node = c.sel?.kind === "node" ? c.sel.id : null;
      if (busy || c.menu) return;
      const textSelected = !!window.getSelection()?.toString();
      if (mod && e.key === "c" && node && !textSelected) c.copyNode(node);
      if (mod && e.key === "v" && c.clip.current && !textSelected) { e.preventDefault(); c.pasteNode(); }
      if (mod && e.key === "d" && node) { e.preventDefault(); c.duplicateNode(node); }
      if (e.key === "F2" && node) { e.preventDefault(); c.renameDialog(node); }
    };
    const onUnload = (e: BeforeUnloadEvent) => { if (c.dirty) e.preventDefault(); };
    window.addEventListener("keydown", onKey);
    window.addEventListener("beforeunload", onUnload);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("beforeunload", onUnload); };
  });
}
