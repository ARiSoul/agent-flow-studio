// "Changed in Claude Code": the disk version of the open Claude Code flow changed while it has
// edits here. The window shows the owned parts that differ (yours − / the disk's +) and two
// choices: discard the edits (the default) or save them over the disk version (asked again,
// naming the parts whose Claude Code changes are lost).
import { ccChangedParts, ccParts, unifiedDiff } from "./ccFlow";
import { useDialog } from "./Dialog";
import { diffLines } from "./diffLines";
import { useI18n } from "./i18n";
import { Modal } from "./Modal";
import type { Doc } from "./types";

export function CCConflict({ mine, disk, onDiscard, onKeep, onClose }: {
  mine: Doc; disk: Doc; onDiscard: () => void; onKeep: () => void; onClose: () => void;
}) {
  const { t } = useI18n();
  const dialog = useDialog();
  const parts = ccChangedParts(mine, disk);
  const a = ccParts(mine), b = ccParts(disk);
  const label = (p: string) => (p === "flow" ? t("cc.partFlow") : t("cc.partStep", { name: p }));
  const keep = async () => {
    const message = parts.length ? t("cc.keepMessage", { parts: parts.map(label).join(", ") }) : t("cc.keepOnlyPlaces");
    if (await dialog.confirm({ title: t("cc.keepTitle"), message, ok: t("cc.keepOk"), danger: true })) onKeep();
  };
  return (
    <Modal title={t("cc.conflictTitle")} onClose={onClose} wide className="cc-conflict"
      foot={<>
        <span className="grow" />
        <button onClick={keep}>{t("cc.keep")}</button>
        <button className="primary" onClick={onDiscard}>{t("cc.discard")}</button>
      </>}>
      <div className="cc-conflict-body">
      <p>{t("cc.conflictIntro")}</p>
      <p className="muted small">{t("cc.diffLegend")}</p>
      {!parts.length && <p className="muted">{t("cc.onlyPlaces")}</p>}
      {parts.map((p) => (
        <section key={p} className="cc-part">
          <h3 className="cc-part-title">{label(p)}</h3>
          <div className="rp-ch-diff">
            <table className="rp-diff mono small"><tbody>
              {diffLines(unifiedDiff(a[p] ?? "", b[p] ?? "")).filter((l) => l.kind !== "meta").map((l, n) => (
                <tr key={n} className={`d-${l.kind}`}>
                  <td className="ln">{l.kind === "hunk" ? "" : l.old ?? ""}</td>
                  <td className="ln">{l.kind === "hunk" ? "" : l.new ?? ""}</td>
                  <td className="tx">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : l.kind === "hunk" ? "" : " "}{l.text}</td>
                </tr>))}
            </tbody></table>
          </div>
        </section>))}
      </div>
    </Modal>);
}
