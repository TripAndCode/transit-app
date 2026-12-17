import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ErrorBanner } from "../../components/ErrorBanner";
import { PageHeader } from "../../components/ui/PageHeader";
import { corridorHref, useCorridors } from "./corridorsApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };

/** Every corridor an admin has named, each a run of places read across operators. */
export function CorridorListPage() {
  const { t } = useTranslation();
  const query = useCorridors();
  const corridors = query.data?.corridors ?? [];
  return (
    <div>
      <PageHeader eyebrow={t("corridors.list_eyebrow")} title={t("corridors.list_title")} subtitle={t("corridors.list_subtitle")} />
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data && corridors.length === 0 && (
        <>
          <p role="note" style={MUTED}>
            {t("corridors.list_none")}
          </p>
          <p style={MUTED}>
            <Link to="/places">{t("corridors.list_places_link")}</Link>
          </p>
        </>
      )}
      {corridors.length > 0 && (
        <ul style={{ listStyle: "none", padding: 0, margin: "16px 0 0", display: "flex", flexDirection: "column", gap: 10 }}>
          {corridors.map((c) => (
            <li key={c.id}>
              <Link to={corridorHref(c.id)}>{c.name}</Link>
              <div style={MUTED}>{c.points
                  .map((p) => (p.place_id == null ? t("corridors.points.unresolved") : (p.name ?? t("places.unnamed"))))
                  .join(t("corridors.arrow"))}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
