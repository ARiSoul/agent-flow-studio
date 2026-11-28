// The New flow window: how to start, as cards (describe it to the assistant, a blank flow with
// one working step, or a template), then the name, title and place. "Describe it" creates the
// blank flow and sends the goal to the flow's assistant (it only edits the draft; you save).
import { useState } from "react";
import { useI18n } from "./i18n";
import { Modal } from "./Modal";
import { locLabel } from "./LibraryManager";
import type { FlowTemplate } from "./types";

export type NewFlowChoice = { start: string; name: string; title: string; location: string; goal: string };
const FLOW_NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;

export function NewFlow({ templates, locations, taken, onDone, connectors = 0, onConnectors }: {
  templates: FlowTemplate[]; locations: string[]; taken: string[];
  /** How many connectors exist; a template that needs one says so, with a way to Connectors. */
  connectors?: number; onConnectors?: () => void;
  onDone: (choice: NewFlowChoice | null) => void;
}) {
  const { t } = useI18n();
  const [start, setStart] = useState("@blank");
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState(locations[0] ?? "local");
  const [goal, setGoal] = useState("");
  const [tried, setTried] = useState(false);
  const nameErr = !FLOW_NAME.test(name.trim()) ? t("app.flowNameHint") : taken.includes(name.trim()) ? t("app.flowExists") : null;
  const goalErr = start === "@describe" && !goal.trim() ? t("new.goalNeeded") : null;
  const dirty = !!(name || title || goal);
  const cards: { id: string; title: string; text: string }[] = [
    { id: "@describe", title: t("new.describe"), text: t("new.describeText") },
    { id: "@blank", title: t("new.blank"), text: t("new.blankText") },
    ...templates.map((x) => ({ id: x.id, title: x.title, text: x.description.split("\n")[0] })),
  ];
  const create = () => {
    setTried(true);
    if (nameErr || goalErr) return;
    onDone({ start, name: name.trim(), title: title.trim() || name.trim(), location, goal: goal.trim() });
  };
  const isTemplate = !start.startsWith("@");
  return (
    <Modal title={t("app.newFlowTitle")} onClose={() => onDone(null)} dirty={dirty} className="new-flow"
      foot={<>
        <span className="grow" />
        <button onClick={() => onDone(null)}>{t("dialog.cancel")}</button>
        <button className="primary" onClick={create}>{isTemplate ? t("app.next") : t("app.create")}</button>
      </>}>
      <div className="new-flow-body" onKeyDown={(e) => {
        // Enter creates (a new line only inside the goal box)
        if (e.key === "Enter" && !(e.target instanceof HTMLTextAreaElement) && !(e.target instanceof HTMLButtonElement)) { e.preventDefault(); create(); }
      }}>
        <span className="field-label" id="new-start">{t("app.startFrom")}</span>
        <div className="start-cards" role="radiogroup" aria-labelledby="new-start" onKeyDown={(e) => {
          const i = cards.findIndex((c) => c.id === start);
          const to = e.key === "ArrowRight" || e.key === "ArrowDown" ? i + 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? i - 1
            : e.key === "Home" ? 0 : e.key === "End" ? cards.length - 1 : null;
          if (to === null) return;
          e.preventDefault();
          const next = cards[(to + cards.length) % cards.length];
          setStart(next.id);
          (e.currentTarget.querySelector(`[data-id="${next.id}"]`) as HTMLElement | null)?.focus();
        }}>
          {cards.map((c) => (
            <button key={c.id} data-id={c.id} role="radio" aria-checked={start === c.id} tabIndex={start === c.id ? 0 : -1}
              className={`start-card${start === c.id ? " on" : ""}`} onClick={() => setStart(c.id)}>
              <b>{c.title}</b><span className="start-card-text" title={c.text}>{c.text}</span>
            </button>))}
        </div>
        {isTemplate && templates.find((x) => x.id === start)?.params && Object.values(templates.find((x) => x.id === start)!.params)
          .some((p) => p.kind === "connector") && (
          <p className="new-flow-note small">{connectors ? t("new.needsConnector") : t("new.noConnector")}
            {!connectors && onConnectors && <> <button className="link small" onClick={() => { onDone(null); onConnectors(); }}>{t("new.openConnectors")}</button></>}
          </p>)}
        {start === "@describe" && (
          <label className="field"><span className="field-label">{t("new.goal")}</span>
            <textarea rows={3} value={goal} placeholder={t("new.goalPlaceholder")} onChange={(e) => setGoal(e.target.value)}
              className={tried && goalErr ? "bad" : ""} />
            {tried && goalErr ? <span className="field-err">{goalErr}</span> : <span className="field-hint">{t("new.goalHint")}</span>}
          </label>)}
        <div className="grid2">
          <label className="field"><span className="field-label">{t("app.flowName")}</span>
            <input value={name} placeholder="my-flow" onChange={(e) => setName(e.target.value)} className={tried && nameErr ? "bad" : ""} />
            {tried && nameErr ? <span className="field-err">{nameErr}</span> : <span className="field-hint">{t("app.flowNameHint")}</span>}
          </label>
          <label className="field"><span className="field-label">{t("app.flowTitle")}</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        </div>
        {locations.length > 1 && (
          <label className="field"><span className="field-label">{t("loc.where")}</span>
            <select value={location} onChange={(e) => setLocation(e.target.value)}>
              {locations.map((l) => <option key={l} value={l}>{locLabel(t, l)}</option>)}
            </select></label>)}
      </div>
    </Modal>
  );
}
