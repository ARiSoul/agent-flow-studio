/** The canvas handlers of the editor: moves and resizes (into the layout), selection, Delete,
 * and new links (a control link between nodes, or a data link from an output dot to an input). */
import { ccDropEdges, ccRemoveStep } from "../ccEdit";
import { useCallback, type Dispatch, type SetStateAction } from "react";
import type { Connection, Edge, EdgeChange, IsValidConnection, Node, NodeChange } from "@xyflow/react";
import { removeNode, setSavedSize, uniqueKey, type NodeStyle } from "../model";
import { INPUTS_NODE } from "../nodes";
import type { Doc, Selection } from "../types";
import { parseDataEdge, type EditorCtx } from "./shared";

type Dims = Record<string, { width: number; height: number }>;

export function useCanvasHandlers({ doc, update, setSel, setDims, nodeStyle, flash, t, showData }: Pick<EditorCtx, "doc" | "flash" | "t" | "update">
  & { setSel: (s: Selection) => void; setDims: Dispatch<SetStateAction<Dims>>; nodeStyle: NodeStyle; showData: boolean }) {
  const onNodesChange = useCallback((changes: NodeChange[]) => {
    const moves = changes.filter((c) => c.type === "position" && c.position);
    if (moves.length) update((d: Doc) => {
      d.spec.layout = d.spec.layout ?? {};
      for (const c of moves) if (c.type === "position" && c.position) {
        d.spec.layout[c.id] = { ...d.spec.layout[c.id], x: Math.round(c.position.x), y: Math.round(c.position.y) };
      }
    }, false);
    // the resize handles: the new size goes into the layout (with the position, which moves when
    // a node is resized from its top or left side)
    const sized = changes.filter((c) => c.type === "dimensions" && c.dimensions && c.resizing !== undefined);
    if (sized.length) update((d: Doc) => {
      d.spec.layout = d.spec.layout ?? {};
      for (const c of sized) if (c.type === "dimensions" && c.dimensions) {
        const w = Math.round(c.dimensions.width), h = Math.round(c.dimensions.height);
        // only a size the flow format accepts (40–4000 × 30–4000); anything else keeps the old one;
        // each node style keeps its own size
        if (w >= 40 && w <= 4000 && h >= 30 && h <= 4000) setSavedSize(d.spec, c.id, nodeStyle, { w, h });
      }
    }, false);
    const dimsCh = changes.filter((c) => c.type === "dimensions" && c.dimensions);
    if (dimsCh.length) setDims((p) => {
      const n = { ...p };
      for (const c of dimsCh) if (c.type === "dimensions" && c.dimensions) n[c.id] = c.dimensions;
      return n;
    });
    for (const c of changes) {
      if (c.type === "select" && c.selected) setSel({ kind: "node", id: c.id });
    }
  }, [update, nodeStyle, setDims, setSel]);
  const onEdgesChange = useCallback((changes: EdgeChange[]) => {
    for (const c of changes) {
      if (c.type !== "select" || !c.selected) continue;
      if (c.id.startsWith("d:")) setSel({ kind: "data", ...parseDataEdge(c.id) });
      else setSel({ kind: "edge", index: Number(c.id.slice(1)) });
    }
  }, [setSel]);
  // Delete on the canvas: one single change (one undo step) for nodes and links
  const onDelete = useCallback(({ nodes: ns, edges: es }: { nodes: Node[]; edges: Edge[] }) => {
    if (!doc) return;
    const ids = ns.map((n) => n.id).filter((id) => id !== doc.spec.start);
    if (ids.length < ns.length) flash(t("app.startNotDeleted"), true);
    const drop = new Set(es.filter((e) => e.id.startsWith("e")).map((e) => Number(e.id.slice(1))));
    const links = es.filter((e) => e.id.startsWith("d:")).map((e) => parseDataEdge(e.id));
    if (!ids.length && !drop.size && !links.length) return;
    update((d: Doc) => {
      ccDropEdges(d, drop);  // a Claude Code flow: the side entries of the links go too
      d.spec.edges = (d.spec.edges ?? []).filter((_, i) => !drop.has(i));
      for (const l of links) { const i = d.spec.agents[l.agent]?.inputs?.[l.input]; if (i) delete i.from; }
      for (const id of ids) { ccRemoveStep(d, id); removeNode(d.spec, id); }
    });
    setSel(null);
  }, [doc, update, t, flash, setSel]);
  // Data link: an output port (out:<x>) onto an input port (in:<y>) sets that input's `from`;
  // onto "+ input" (in:+) or the node's top handle it creates an input named after the output.
  const isValidConnection: IsValidConnection = useCallback((c) => {
    if (!doc || c.source === c.target) return false;
    if (c.sourceHandle?.startsWith("out:")) return c.target in doc.spec.agents;
    return true;
  }, [doc]);
  const onConnect = useCallback((c: Connection) => {
    if (!doc || !c.source || !c.target || c.source === c.target) return;
    if (c.sourceHandle?.startsWith("out:")) {
      const out = c.sourceHandle.slice(4), target = c.target;
      const ref = c.source === INPUTS_NODE ? `input.${out}` : `${c.source}.${out}`;  // the run inputs card
      if (!(target in doc.spec.agents)) return flash(t("app.dataToGate"), true);
      const ins = doc.spec.agents[target].inputs ?? {};
      const th = c.targetHandle?.startsWith("in:") && c.targetHandle !== "in:+" ? c.targetHandle.slice(3) : null;
      if (th && ins[th]?.from === ref) return flash(t("app.edgeExists"), true);
      const name = th ?? uniqueKey(Object.keys(ins), out);
      update((d: Doc) => {
        const a = d.spec.agents[target];
        a.inputs = { ...a.inputs, [name]: { ...a.inputs?.[name], from: ref } };
      });
      if (!showData) flash(t("app.dataLinkHidden"));
      setSel({ kind: "data", agent: target, input: name });
      return;
    }
    if ((doc.spec.edges ?? []).some((e) => e.from === c.source && e.to === c.target)) return flash(t("app.edgeExists"), true);
    const index = (doc.spec.edges ?? []).length;
    update((d: Doc) => { d.spec.edges = [...(d.spec.edges ?? []), { from: c.source!, to: c.target!, when: "" }]; });
    setSel({ kind: "edge", index });
  }, [doc, update, t, showData, flash, setSel]);
  return { onNodesChange, onEdgesChange, onDelete, isValidConnection, onConnect };
}
