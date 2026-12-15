import { Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useMatch } from "react-router-dom";
import { useAgencies } from "../api/hooks";
import { useAgencyId } from "../api/useAgencyId";
import { MOBILE_BREAKPOINT_QUERY, useMediaQuery } from "../hooks/useMediaQuery";
import { AgencyPicker } from "./AgencyPicker";
import { openCommandPalette } from "./commandPaletteEvents";
import { DataFreshness } from "./DataFreshness";
import "./shellStrip.css";

/** The band above every agency screen: which agency and how fresh its data
 *  is (on Live, whose status panel states the live reading, only the analyzed
 *  day), then the screen's scope (portaled into the slot by `ScopeBar`) on a
 *  line of its own, so the scope starts at the same edge whatever the
 *  agency's name. A phone has no rail, so search takes the picker's place
 *  there and the picker stays in the More sheet. */
export function ShellStrip({ onSlot }: { onSlot: (el: HTMLElement | null) => void }) {
  const { t } = useTranslation();
  const phone = useMediaQuery(MOBILE_BREAKPOINT_QUERY);
  const id = useAgencyId();
  const { data: agencies, isPending: agenciesPending } = useAgencies();
  const through = agencies?.find((a) => a.agency_id === id)?.latest_data_date ?? null;
  const onLive = useMatch("/agencies/:agencyId/live") != null;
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
      {id != null && !agenciesPending && <DataFreshness agencyId={id} through={through} live={!onLive} />}
      <div ref={onSlot} className="shell-strip__slot" />
    </div>
  );
}
