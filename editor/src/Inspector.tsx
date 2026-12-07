import { type ReactNode } from "react";
import { useI18n } from "./i18n";
import { MoreMenu } from "./RunParts";
import { AgentPanel } from "./inspectorPanels/AgentPanel";
import { FlowPanel } from "./inspectorPanels/FlowPanel";
import { EdgePanel, GatePanel } from "./inspectorPanels/GatePanel";
import { type Props } from "./inspectorPanels/shared";
import { CCAgentPanel, CCEdgePanel, CCFlowPanel, CCGatePanel } from "./inspectorPanels/CCPanels";

export function Inspector(p: Props) {
  const { t } = useI18n();
  const { doc, sel } = p;
  if (p.cc) return <CCInspector {...p} cc={p.cc} />;
  let title = t("insp.flow"), body: ReactNode = <FlowPanel doc={doc} catalog={p.catalog} update={p.update} openProviders={p.openProviders} flows={(p.flows ?? []).filter((f) => f !== doc.spec.name)} />;
  if (sel?.kind === "node" && sel.id in doc.spec.agents) {
    title = t("insp.agent");
    body = <AgentPanel key={sel.id} id={sel.id} {...p} />;
  } else if (sel?.kind === "data" && sel.agent in doc.spec.agents) {
    const from = doc.spec.agents[sel.agent].inputs?.[sel.input]?.from;
    title = t("insp.dataLink");
    body = <>
      <p className="edge-title"><code>{from ?? "—"}</code> → <code>{sel.agent}.{sel.input}</code></p>
      <AgentPanel key={sel.agent} id={sel.agent} focus={sel.input} {...p} />
    </>;
  } else if (sel?.kind === "node" && sel.id in (doc.spec.gates ?? {})) {
    title = t("insp.gate");
    body = <GatePanel key={sel.id} id={sel.id} {...p} />;
  } else if (sel?.kind === "edge" && doc.spec.edges?.[sel.index]) {
    title = t("insp.edge");
    body = <EdgePanel index={sel.index} doc={doc} val={p.val} update={p.update} />;
  }
  return (
    <aside className="inspector">
      <div className="panel-head">
        <h2>{title}</h2>
        {sel && <>
          <button className="small" onClick={() => p.select(null)} title={t("insp.backToFlow")}>← {t("insp.flow")}</button>
          <MoreMenu label={t("insp.more")} items={[{ label: `${t("insp.delete")}…`, danger: true,
            disabled: sel.kind === "node" && sel.id === doc.spec.start,
            title: sel.kind === "node" && sel.id === doc.spec.start ? t("insp.changeStartFirst")
              : sel.kind === "data" ? t("insp.deleteLinkTitle") : t("insp.deleteTitle"),
            onSelect: () => p.remove(sel) }]} />
        </>}
      </div>
      <div className="panel-body">{body}</div>
    </aside>
  );
}

/** A Claude Code flow: its own panels (what its files hold), the same frame. */
function CCInspector(p: Props & { cc: NonNullable<Props["cc"]> }) {
  const { t } = useI18n();
  const { doc, sel, cc } = p;
  let title = t("insp.flow"), body: ReactNode = <CCFlowPanel doc={doc} update={p.update} cc={cc} dirty={!!p.dirty} reload={p.ccReload} />;
  if (sel?.kind === "node" && sel.id in doc.spec.agents) {
    title = t("insp.agent");
    body = <CCAgentPanel key={sel.id} id={sel.id} doc={doc} update={p.update} select={p.select} catalog={p.catalog} cc={cc} />;
  } else if (sel?.kind === "node" && sel.id in (doc.spec.gates ?? {})) {
    title = t("insp.gate");
    body = <CCGatePanel key={sel.id} id={sel.id} doc={doc} update={p.update} select={p.select} cc={cc} />;
  } else if (sel?.kind === "edge" && doc.spec.edges?.[sel.index]) {
    title = t("insp.edge");
    body = <CCEdgePanel index={sel.index} doc={doc} update={p.update} />;
  }
  return (
    <aside className="inspector">
      <div className="panel-head">
        <h2>{title}</h2>
        {sel && <>
          <button className="small" onClick={() => p.select(null)} title={t("insp.backToFlow")}>← {t("insp.flow")}</button>
          <MoreMenu label={t("insp.more")} items={[{ label: `${t("insp.delete")}…`, danger: true, disabled: cc.readOnly,
            title: t("insp.deleteTitle"), onSelect: () => p.remove(sel) }]} />
        </>}
      </div>
      <div className="panel-body">{body}</div>
    </aside>
  );
}
