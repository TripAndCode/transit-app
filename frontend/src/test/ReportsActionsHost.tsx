import { useState, type ReactNode } from "react";
import { ReportsActionsSlotContext } from "../components/reportsActionsSlot";

/** The Reports header's actions place, as SavedExportTab provides it. */
export function ReportsActionsHost({ children }: { children: ReactNode }) {
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  return (
    <>
      <div ref={setSlot} data-testid="reports-actions" />
      <ReportsActionsSlotContext value={slot}>{children}</ReportsActionsSlotContext>
    </>
  );
}
