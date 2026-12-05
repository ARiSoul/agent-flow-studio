// How the flow is arranged on the canvas (the flow's `arrange`): the nodes read it to put the
// handles of the step links on top/bottom (top to bottom) or on their sides (left to right).
import { createContext } from "react";
import type { Arrange } from "./types";

export const ArrangeCtx = createContext<Arrange>("vertical");
export const ARRANGES: Arrange[] = ["vertical", "horizontal", "rows"];
/** px from an agent's top to the side handle of its step links: by its head, above its ports. */
export const STEP_NEAR = 16;
/** A mark for each way (on the Arrange button and in its menu). */
export const ARRANGE_ICON: Record<Arrange, string> = { vertical: "↓", horizontal: "→", rows: "↩" };
