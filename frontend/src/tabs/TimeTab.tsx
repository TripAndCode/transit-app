import { lazy } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation } from "react-router-dom";
import { PageHeader } from "../components/ui/PageHeader";
import { TIME_REPORT_TYPES } from "../routes/destinations";
import { loadAnalysisTab } from "../routes/lazyTabs";
import { retiredReportSearch } from "../routes/retiredReports";

const AnalysisTab = lazy(loadAnalysisTab);

export function TimeTab() {
  const { t } = useTranslation();
  const retired = retiredReportSearch(useLocation().search);
  if (retired != null) return <Navigate to={{ search: retired }} replace />;
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <PageHeader title={t("nav.time")} />
      <div style={{ flex: 1, minHeight: 0 }}>
        <AnalysisTab reportTypes={TIME_REPORT_TYPES} />
      </div>
    </div>
  );
}
