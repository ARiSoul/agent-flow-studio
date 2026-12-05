// "Look for skills again": the machine's Claude Code skills (personal, CLI plugins, the desktop
// app's plugins) are kept in a cache; Refresh reads them again and says what changed, and which
// place was not found (the desktop app's folder may move in an update).
import { useState } from "react";
import { useI18n } from "./i18n";
import type { SkillsOut } from "./types";

type Found = NonNullable<SkillsOut["refresh"]>;

/** Up to SHOWN names, then "and n more" (all of them in the tooltip). */
const SHOWN = 5;

export function SkillsRefresh({ refresh, data }: { refresh: () => Promise<Found | undefined>; data: SkillsOut | null }) {
  const { t } = useI18n();
  const few = (names: string[]) => names.length <= SHOWN ? names.join(", ")
    : `${names.slice(0, SHOWN).join(", ")} ${t("skills.andMore", { n: String(names.length - SHOWN) })}`;
  const [busy, setBusy] = useState(false);
  const [got, setGot] = useState<Found | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setErr(null);
    try { setGot((await refresh()) ?? null); } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const missing = got?.missing_sources ?? (data?.sources ?? []).filter((s) => !s.found);
  return (
    <div className="skills-refresh">
      <button type="button" onClick={go} disabled={busy}>{busy ? t("skills.refreshing") : t("skills.refresh")}</button>
      <div className="small" aria-live="polite">
        {got && <span>{t("skills.refreshed", { n: String(got.count) })}
          {got.added.length > 0 && <> · <span title={got.added.join("\n")}>{t("skills.added", { names: few(got.added) })}</span></>}
          {got.removed.length > 0 && <> · <span title={got.removed.join("\n")}>{t("skills.removed", { names: few(got.removed) })}</span></>}
          {!got.added.length && !got.removed.length && <> · {t("skills.noChange")}</>}</span>}
        {missing.length > 0 && (
          <details className="muted skills-missing">
            <summary>{missing.length === 1 ? t("skills.notFound1") : t("skills.notFoundN", { n: String(missing.length) })}</summary>
            {missing.map((s) => <p key={s.kind}>{t(`skills.missing.${s.kind}` as never, { path: s.path })}</p>)}
          </details>)}
        {err && <p className="bad" role="alert">{err}</p>}
      </div>
    </div>
  );
}
