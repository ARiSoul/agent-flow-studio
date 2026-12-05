// A text field with a list of suggestions (models, flow names). Unlike a native <datalist>, the
// list shows every option when it opens, even with a value in the field; typing filters it. Any
// text stays allowed (a full model ID). The list is drawn on the page (a portal with a fixed
// position), so a window or panel that scrolls or hides overflow never cuts it.
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { useI18n } from "./i18n";
import { comboShown, type ComboOption } from "./comboShown.ts";

export type { ComboOption };

const LIST_MAX = 260;  // px, as .combo-list's max-height

export function ComboInput({ value, onChange, options, placeholder, disabled, className, label }: {
  value: string; onChange: (v: string) => void; options: ComboOption[];
  placeholder?: string; disabled?: boolean; className?: string;
  /** The field's name when no <label> wraps it. */
  label?: string;
}) {
  const { t } = useI18n();
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(false);
  const [at, setAt] = useState(-1);
  const [pos, setPos] = useState<CSSProperties>({});
  // Only a real pointer move marks a row: a list that opens under a still pointer (after a pick)
  // gets enter/move events too, and they would take the mark from the keyboard.
  const pointer = useRef("");
  const moved = (e: { clientX: number; clientY: number }) => {
    const at = `${e.clientX},${e.clientY}`;
    if (at === pointer.current) return false;
    pointer.current = at;
    return true;
  };
  const shown = comboShown(options, value, typed);

  const place = useCallback(() => {
    const r = input.current?.getBoundingClientRect();
    if (!r) return;
    const below = window.innerHeight - r.bottom, above = r.top;
    const up = below < Math.min(LIST_MAX, 160) && above > below;
    setPos({ left: r.left, width: r.width, ...(up ? { bottom: window.innerHeight - r.top + 2 } : { top: r.bottom + 2 }) });
  }, []);
  const show = (all: boolean) => {
    if (disabled) return;
    place();
    if (all) { setTyped(false); setAt(options.findIndex((o) => o.value === value)); }
    setOpen(true);
  };
  const close = () => { setOpen(false); setTyped(false); setAt(-1); };
  const pick = (o?: ComboOption) => { if (o) onChange(o.value); close(); };

  useLayoutEffect(() => {
    if (!open) return;
    const again = () => place();
    window.addEventListener("resize", again);
    window.addEventListener("scroll", again, true);  // any panel that scrolls
    return () => { window.removeEventListener("resize", again); window.removeEventListener("scroll", again, true); };
  }, [open, place]);
  useEffect(() => {  // the marked row stays in view
    if (open && at >= 0) list.current?.querySelector(`[data-i="${at}"]`)?.scrollIntoView({ block: "nearest" });
  }, [open, at]);

  return (
    <span className={`combo${className ? ` ${className}` : ""}`}>
      <input ref={input} role="combobox" aria-expanded={open} aria-controls={`${id}-list`} aria-autocomplete="list"
        aria-activedescendant={open && shown[at] ? `${id}-${at}` : undefined} aria-label={label}
        className={className} value={value} placeholder={placeholder} disabled={disabled} autoComplete="off" spellCheck={false}
        onClick={() => !open && show(true)}
        onBlur={close}
        onChange={(e) => { onChange(e.target.value); setTyped(true); setAt(0); if (!open) { place(); setOpen(true); } }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            if (!open) show(true); else setAt((i) => Math.min(i + 1, shown.length - 1));
          } else if (e.key === "ArrowUp" && open) { e.preventDefault(); setAt((i) => Math.max(i - 1, 0)); }
          else if (e.key === "Enter" && open && shown[at]) { e.preventDefault(); pick(shown[at]); }
          else if (e.key === "Escape" && open) {  // closes the list, not the window it is in
            e.preventDefault(); e.stopPropagation(); e.nativeEvent.stopImmediatePropagation(); close();
          }
        }} />
      <button type="button" className="combo-toggle" tabIndex={-1} disabled={disabled}
        aria-label={t("combo.show")} title={t("combo.show")}
        onMouseDown={(e) => e.preventDefault()}
        onClick={(e) => { e.preventDefault(); input.current?.focus(); if (open) close(); else show(true); }}>▾</button>
      {open && shown.length > 0 && createPortal(
        <ul ref={list} id={`${id}-list`} role="listbox" className="combo-list" style={pos} aria-label={label ?? placeholder}>
          {shown.map((o, i) => (
            <li key={o.value} id={`${id}-${i}`} data-i={i} role="option" aria-selected={o.value === value}
              className={`${i === at ? "at" : ""}${o.value === value ? " on" : ""}`}
              onMouseDown={(e) => { e.preventDefault(); moved(e); pick(o); }}
              onMouseMove={(e) => { if (moved(e)) setAt(i); }}>
              <span className="combo-value">{o.value}</span>
              {o.label && <span className="combo-label">{o.label}</span>}
            </li>))}
        </ul>, document.body)}
    </span>
  );
}
