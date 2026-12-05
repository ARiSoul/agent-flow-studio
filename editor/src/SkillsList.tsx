// One list of skills for every level (Studio window, workspace settings, flow and agent panels):
// a checkbox per skill, in groups (this workspace, a repository, my Claude Code skills, a plugin).
// A skill turned off above shows "off in <level>"; turning it on here asks to turn it on there too.
import { useMemo, useState } from "react";
import { useDialog } from "./Dialog";
import { useI18n } from "./i18n";
import {
  alsoOn, countOn, groups, isOn, matching, offAbove, setOn, type Group, type Parent, type SkillInfo,
} from "./skillsState.ts";

export type SkillsParent = Parent & { turnOn: (names: string[]) => void | Promise<void> };

export function SkillsList({ skills, off, parents, onChange, label, count = true }: {
  skills: SkillInfo[]; off: string[]; parents: SkillsParent[];
  onChange: (off: string[]) => void | Promise<void>;
  label: string;  // this level, for the screen reader ("Skills of the flow fix")
  /** Show the "n of m on" count (off where the section's header already says it). */
  count?: boolean;
}) {
  const { t } = useI18n();
  const dialog = useDialog();
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const shown = useMemo(() => matching(skills, q), [skills, q]);
  const grouped = useMemo(() => groups(shown), [shown]);
  const on = countOn(skills, off, parents);

  /** Turns names on or off here; on, after asking, also in the levels above that turned them off. */
  const turn = async (names: string[], want: boolean) => {
    setErr(null);
    try { await turnNow(names, want); } catch (e) { setErr(t("skills.saveFailed", { error: String((e as Error).message ?? e) })); }
  };
  const turnNow = async (names: string[], want: boolean) => {
    if (want) {
      const above = alsoOn(names, parents);
      if (above.length) {
        const levels = above.map((a) => a.label).join(", ");
        const ok = await dialog.confirm({
          title: t(names.length === 1 ? "skills.alsoOnTitle1" : "skills.alsoOnTitleN", { name: names[0], n: String(names.length), levels }),
          message: t(names.length === 1 ? "skills.alsoOnMessage1" : "skills.alsoOnMessage", { levels }),
          ok: t("skills.turnOnAll", { levels }) });
        if (!ok) return;
        for (const a of above) await parents.find((p) => p.label === a.label)!.turnOn(a.names);
      }
    }
    await onChange(setOn(off, names, want));
  };

  const groupTitle = (g: Group) =>
    g.kind === "workspace" ? t("skills.group.workspace")
      : g.kind === "root" ? t("skills.group.root", { name: g.name })
      : g.kind === "personal" ? t("skills.group.personal")
      : t(g.kind === "app" ? "skills.group.app" : "skills.group.plugin", { name: g.name });

  return (
    <div className="skills-list" role="group" aria-label={label}>
      <div className="skills-head">
        {count && grouped.length > 1 && <span className="muted small">{t("skills.countOn", { on: String(on), all: String(skills.length) })}</span>}
        <input type="search" className="skills-find" value={q} placeholder={t("skills.find")}
          aria-label={t("skills.find")} onChange={(e) => setQ(e.target.value)} />
      </div>
      {err && <p className="bad small" role="alert">{err}</p>}
      {!skills.length && <p className="muted small">{t("skills.none")}</p>}
      {skills.length > 0 && !shown.length && <p className="muted small">{t("skills.noMatch")}</p>}
      {grouped.map((g) => {
        const n = countOn(g.items, off, parents);
        const all = n === g.items.length;
        return (
          <details key={g.key} className="skills-group" open={!!q || grouped.length === 1}>
            <summary>
              <span className="skills-group-title">{groupTitle(g)}</span>
              <span className="muted small">{t("skills.groupOn", { on: String(n), all: String(g.items.length) })}</span>
              <button type="button" className="link small" onClick={(e) => { e.preventDefault(); turn(g.items.map((s) => s.name), !all); }}>
                {all ? t("skills.groupOff") : t("skills.groupOn2")}
              </button>
            </summary>
            <ul className="skills-rows">
              {g.items.map((s) => {
                const above = offAbove(s.name, parents);
                const checked = isOn(s.name, off, parents);
                return (
                  <li key={s.name} className={checked ? "" : "off"}>
                    <label title={s.description}>
                      <input type="checkbox" checked={checked} onChange={(e) => turn([s.name], e.target.checked)} />
                      <code className="skills-name">{s.name}</code>
                      <span className="skills-desc">{s.description || t("skills.noDescription")}</span>
                      {above.length > 0 && <span className="skills-above small">{t("skills.offIn", { levels: above.join(", ") })}</span>}
                    </label>
                  </li>);
              })}
            </ul>
          </details>);
      })}
    </div>
  );
}
