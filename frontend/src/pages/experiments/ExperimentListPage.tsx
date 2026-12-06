import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ErrorBanner } from "../../components/ErrorBanner";
import { PageHeader } from "../../components/ui/PageHeader";
import { formatDateRange } from "../../utils/format";
import { experimentHref, useExperiments } from "./experimentsApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };

/** Every experiment an admin has defined, newest period first. */
export function ExperimentListPage() {
  const { t } = useTranslation();
  const query = useExperiments();
  const experiments = query.data?.experiments ?? [];
  return (
    <div>
      <PageHeader eyebrow={t("experiments.list_eyebrow")} title={t("experiments.list_title")} subtitle={t("experiments.list_subtitle")} />
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data && experiments.length === 0 && <p style={MUTED}>{t("experiments.list_none")}</p>}
      {experiments.length > 0 && (
        <ul style={{ listStyle: "none", padding: 0, margin: "16px 0 0", display: "flex", flexDirection: "column", gap: 10 }}>
          {experiments.map((e) => (
            <li key={e.id}>
              <Link to={experimentHref(e.id)}>{e.name}</Link>
              <div style={MUTED}>{formatDateRange(e.start_date, e.end_date)}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
