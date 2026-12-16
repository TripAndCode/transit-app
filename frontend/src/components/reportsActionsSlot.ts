import { createContext } from "react";

/** The place beside the Reports title where the open document puts its
 *  page-level actions (the period summary's Export menu). The header and the
 *  document are far apart in the tree, so the place travels by context; null
 *  where the open document has no such actions. */
export const ReportsActionsSlotContext = createContext<HTMLElement | null>(null);
