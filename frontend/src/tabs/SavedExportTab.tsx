import { lazy, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import { scopeToQueryString, useScope } from "../api/scope";
import { useAgencyId } from "../api/useAgencyId";
import { REPORTS_VIEWS, SAVED_REPORT_TYPES, destHref, reportsView, savedTarget } from "../routes/destinations";
import { loadAnalysisTab, loadReportsHomeTab, loadRevisionsView } from "../routes/lazyTabs";
import { SCREEN_STRIP_STYLE, screenStripLinkStyle } from "../components/screenStrip";
import { PageHeader } from "../components/ui/PageHeader";
import { ReportsActionsSlotContext } from "../components/reportsActionsSlot";

const ReportsHomeTab = lazy(loadReportsHomeTab);
const AnalysisTab = lazy(loadAnalysisTab);
const RevisionsView = lazy(loadRevisionsView);

/** Reports: the printable period summary, the saved analyses list, the
 *  export documents (council summary, delay reference), and the timetable
 *  revisions compared stop by stop, picked by `doc`.
 *  The document links carry only the shared scope plus `doc`: every
 *  document shares one path, and a leftover `report` would force the
 *  export view. */
export function SavedExportTab() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const { search } = useLocation();
  const [ctx] = useScope();
  const id = useAgencyId();
  const [actionsSlot, setActionsSlot] = useState<HTMLElement | null>(null);
  if (id == null) return null;
  if (params.has("view")) return <Navigate to={savedTarget(id, search)} replace />;
  const doc = params.get("doc");
  const view = reportsView(doc, params.get("report"));
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      {/* One heading and one line for every document, above the strip that
          picks one, so switching documents leaves the question in place. The
          period summary puts its Export menu beside the title. */}
      <PageHeader
        title={t("saved.title")}
        subtitle={t("saved.subtitle")}
        actions={view === "summary" ? <div ref={setActionsSlot} className="reports-actions" /> : undefined}
      />
      <nav aria-label={t("saved.title")} style={SCREEN_STRIP_STYLE}>
        {REPORTS_VIEWS.map(({ view: v, labelKey, extra }) => (
          <Link
            key={v}
            to={destHref(id, "reports", scopeToQueryString(ctx), extra)}
            aria-current={v === view ? "page" : undefined}
            style={screenStripLinkStyle(v === view)}
          >
            {t(labelKey)}
          </Link>
        ))}
      </nav>
      <div style={{ flex: 1, minHeight: 0 }}>
        <ReportsActionsSlotContext value={actionsSlot}>
          {view === "reports" ? (
            <AnalysisTab
              reportTypes={SAVED_REPORT_TYPES}
              defaultReport={doc === "certificate" ? "delay_certificate" : "council_summary"}
            />
          ) : view === "revisions" ? (
            <RevisionsView />
          ) : (
            <ReportsHomeTab />
          )}
        </ReportsActionsSlotContext>
      </div>
    </div>
  );
}
