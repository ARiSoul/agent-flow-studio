// The Studio window: what this machine's studio gives every level below it. The default model
// (agent → flow → workspace → studio → AFS_MODEL → Claude Code's) and the skills of the studio's
// own workspace, with Refresh to look for the machine's skills again.
import { useEffect, useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import { Modal } from "./Modal";
import { aboveWorkspace } from "./modelSource.ts";
import { ModelField } from "./ModelField.tsx";
import { SkillsList } from "./SkillsList";
import { SkillsRefresh } from "./SkillsRefresh";
import type { StudioSettingsOut } from "./types";
import { wsErrorText } from "./Workspaces";
import { useSkills } from "./useSkills";

export function StudioWindow({ onClose, flash }: { onClose: () => void; flash: (text: string, bad?: boolean) => void }) {
  const { t, lang } = useI18n();
  const [meta, setMeta] = useState<StudioSettingsOut | null>(null);
  const [model, setModel] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const sk = useSkills("studio");
  useEffect(() => {
    api.studioSettings().then((m) => { setMeta(m); setModel(m.settings.model ?? ""); }).catch((e) => setErr(String(e)));
  }, []);
  const saved = meta?.settings.model ?? "";
  const dirty = model.trim() !== saved;
  const save = async () => {
    setErr(null);
    try {
      const m = await api.saveStudioSettings({ model: model.trim() || null });
      setMeta({ ...meta!, ...m }); setModel(m.settings.model ?? "");
      flash(t("studio.saved"));
    } catch (e) { setErr(wsErrorText(e, lang)); }
  };
  const cli = meta?.cli_models;
  const below = aboveWorkspace(null, meta?.env_model ?? null, cli);  // with no studio model
  return (
    <Modal title={t("studio.title")} meta={t("studio.meta")} metaTitle={meta?.file} onClose={onClose} dirty={dirty} wide
      foot={<>
        <button className="primary" disabled={!dirty} onClick={save}>{t("studio.saveModel")}</button>
        <button disabled={!dirty} onClick={() => setModel(saved)}>{t("studio.revert")}</button>
      </>}>
      <div className="studio-win">
        <section aria-labelledby="studio-model">
          <h3 id="studio-model">{t("studio.model")}</h3>
          <p className="muted small">{t("studio.modelHint")}</p>
          <label className="field"><span className="field-label">{t("studio.modelName")}</span>
            <ModelField value={model} label={t("studio.modelName")} above={below} here="studio" cli={cli} disabled={!meta}
              models={meta?.models ?? []} onChange={setModel} /></label>
          {err && <p className="bad small" role="alert">{err}</p>}
        </section>
        <section aria-labelledby="studio-skills">
          <h3 id="studio-skills">{t("studio.skills")}</h3>
          <p className="muted small">{t("studio.skillsHint")}</p>
          <SkillsRefresh refresh={sk.refresh} data={sk.data} />
          <p className="muted small">{t("skills.savedAtOnce")}</p>
          {sk.data ? <SkillsList skills={sk.data.skills} off={sk.data.top.off} parents={[]} label={t("studio.skills")}
            onChange={(off) => sk.setTopOff(off)} />
            : <p className="muted small">{sk.error ?? t("app.loading")}</p>}
        </section>
      </div>
    </Modal>
  );
}
