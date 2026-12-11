import { Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAgencies } from "../api/hooks";
import { useAgencyId } from "../api/useAgencyId";
import { MOBILE_BREAKPOINT_QUERY, useMediaQuery } from "../hooks/useMediaQuery";
import { AgencyPicker } from "./AgencyPicker";
import { openCommandPalette } from "./commandPaletteEvents";
import { DataFreshness } from "./DataFreshness";
import "./shellStrip.css";

/** The one row above every agency screen: which agency, the screen's scope
 *  (portaled into the slot by `ScopeBar`), and how fresh the data is. A phone
 *  has no rail, so search and the agency picker trade places there: search
 *  opens the row, and the picker stays in the More sheet. */
export function ShellStrip({ onSlot }: { onSlot: (el: HTMLElement | null) => void }) {
  const { t } = useTranslation();
  const phone = useMediaQuery(MOBILE_BREAKPOINT_QUERY);
  const id = useAgencyId();
  const { data: agencies, isPending: agenciesPending } = useAgencies();
  const through = agencies?.find((a) => a.agency_id === id)?.latest_data_date ?? null;
  return (
    <div className="shell-strip">
      {phone ? (
        <button
          type="button"
          className="shell-strip__search print-hide"
          aria-label={t("topbar.ask_placeholder")}
          onClick={() => openCommandPalette()}
        >
          <Search size={18} strokeWidth={1.75} aria-hidden />
        </button>
      ) : (
        <AgencyPicker className="shell-strip__agency print-hide" menuClassName="shell-strip__agency-menu" />
      )}
      <div ref={onSlot} className="shell-strip__slot" />
      {id != null && !agenciesPending && <DataFreshness agencyId={id} through={through} />}
    </div>
  );
}
