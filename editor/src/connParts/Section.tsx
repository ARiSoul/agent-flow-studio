import { useState, type ReactNode } from "react";

/** A folded part of the form; whether it is open is kept per connector type (on this machine). */
export function Section({ id, type, title, open: first, children }: { id: string; type: string; title: string; open?: boolean; children: ReactNode }) {
  const key = `afs.conn.open.${type}.${id}`;
  const [open, setOpen] = useState(() => { try { const v = localStorage.getItem(key); return v === null ? !!first : v === "1"; } catch { return !!first; } });
  return (
    <details className="conn-sec" open={open} onToggle={(e) => {
      const o = (e.currentTarget as HTMLDetailsElement).open; setOpen(o);
      try { localStorage.setItem(key, o ? "1" : "0"); } catch { /* no storage */ }
    }}>
      <summary>{title}</summary>
      <div className="conn-sec-body">{children}</div>
    </details>
  );
}
