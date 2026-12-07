import { useTranslation } from "react-i18next";
import { ErrorBanner } from "../ErrorBanner";
import { issueRefusal } from "./reportCardApi";

/** A report-card read's failure. A stored issue that no longer reads is
 *  refused until an admin withdraws it, which no retry changes, so the banner
 *  names that issue and offers none. */
export function ReportCardError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useTranslation();
  const refusal = issueRefusal(error);
  if (refusal?.code === "issue_unreadable" && refusal.issueId != null) {
    return <ErrorBanner error={error} message={t("report_card.issue_unreadable", { id: refusal.issueId })} />;
  }
  return <ErrorBanner error={error} onRetry={onRetry} />;
}
