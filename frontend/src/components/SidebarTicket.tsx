import { useMatch } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useDefaultPeriodPending } from "../api/useDefaultPeriodPending";
import { useScope } from "../api/scope";
import { AgencyPicker } from "./AgencyPicker";
import { daysLabel, periodLabel } from "./scope/scopePhrases";
import "./sidebarLineMap.css";

/** The agency picker and the period the screen on show covers, as one
 *  ticket at the head of the rail. The period is read-only here: the
 *  screen's own scope bar edits it. Off an agency's pages there is no
 *  period to show. */
export function SidebarTicket() {
  const { t } = useTranslation();
  const onAgencyPage = useMatch("/agencies/:agencyId/*") != null;
  const [scope] = useScope();
  const periodPending = useDefaultPeriodPending();
  return (
    <div className="rail-ticket">
      <div className="rail-ticket-row">
        <span className="rail-ticket-key">{t("nav.ticket_agency")}</span>
        <AgencyPicker className="rail-ticket-agency" />
      </div>
      {onAgencyPage && (
        <>
          <span className="rail-ticket-perf" aria-hidden="true" />
          <div className="rail-ticket-row">
            <span className="rail-ticket-key">{t("nav.ticket_period")}</span>
            {periodPending ? (
              <span className="rail-ticket-period num" aria-busy="true">
                {"\u2014"}
              </span>
            ) : (
              <span className="rail-ticket-when">
                <span className="rail-ticket-period num">{periodLabel(scope, t)}</span>
                <span className="rail-ticket-days">{daysLabel(scope.dow, t)}</span>
              </span>
            )}
          </div>
        </>
      )}
    </div>
  );
}
