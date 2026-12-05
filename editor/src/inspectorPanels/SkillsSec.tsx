// The Skills part of the flow's and the agent's panels: the same list as the workspace settings
// and the Studio window, with the levels above as parents (the workspace or studio, the flow).
import { useI18n } from "../i18n";
import { SkillsList, type SkillsParent } from "../SkillsList";
import { countOn, setOn } from "../skillsState.ts";
import type { Doc } from "../types";
import { useSkills } from "../useSkills";
import { Sec, type Update } from "./shared";

/** The top level as a parent: the workspace's off list, or the studio's in its own workspace. */
function useTop(): { top: SkillsParent | null; skills: ReturnType<typeof useSkills> } {
  const { t } = useI18n();
  const sk = useSkills();
  const d = sk.data;
  const top = d ? {
    label: d.top.level === "studio" ? t("skills.levelStudio") : t("skills.levelWorkspace", { name: d.top.name }),
    off: d.top.off, turnOn: (names: string[]) => sk.setTopOff(setOn(d.top.off, names, true)),
  } : null;
  return { top, skills: sk };
}

export function FlowSkills({ doc, update }: { doc: Doc; update: Update }) {
  const { t } = useI18n();
  const { top, skills } = useTop();
  const off = doc.spec.skills_off ?? [];
  const parents = top ? [top] : [];
  const all = skills.data?.skills ?? [];
  return (
    <Sec id="flow.skills" title={t("skills.title")}
      meta={skills.data ? t("skills.countOn", { on: String(countOn(all, off, parents)), all: String(all.length) }) : undefined}>
      <p className="muted small">{t("skills.flowHint")}</p>
      {skills.data ? <SkillsList count={false} skills={all} off={off} parents={parents}
        label={t("skills.of", { level: t("skills.levelFlow", { name: doc.spec.name }) })}
        onChange={(o) => update((d) => { d.spec.skills_off = o; })} />
        : <p className="muted small">{skills.error ?? t("app.loading")}</p>}
    </Sec>);
}

export function AgentSkills({ id, doc, update }: { id: string; doc: Doc; update: Update }) {
  const { t } = useI18n();
  const { top, skills } = useTop();
  const flowOff = doc.spec.skills_off ?? [];
  const flow: SkillsParent = {
    label: t("skills.levelFlow", { name: doc.spec.name }), off: flowOff,
    turnOn: (names) => update((d) => { d.spec.skills_off = setOn(d.spec.skills_off ?? [], names, true); }),
  };
  const parents = top ? [top, flow] : [flow];
  const off = doc.spec.agents[id]?.skills_off ?? [];
  const all = skills.data?.skills ?? [];
  return (
    <Sec id="agent.skills" title={t("skills.title")} anchor="skills"
      meta={skills.data ? t("skills.countOn", { on: String(countOn(all, off, parents)), all: String(all.length) }) : undefined}>
      <p className="muted small">{t("skills.agentHint")}</p>
      {skills.data ? <SkillsList count={false} skills={all} off={off} parents={parents}
        label={t("skills.of", { level: t("skills.levelAgent", { name: id }) })}
        onChange={(o) => update((d) => { d.spec.agents[id].skills_off = o; })} />
        : <p className="muted small">{skills.error ?? t("app.loading")}</p>}
    </Sec>);
}
