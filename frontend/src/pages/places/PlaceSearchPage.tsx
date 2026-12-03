import { useDeferredValue, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useUrlState } from "../../api/useUrlState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { PageHeader } from "../../components/ui/PageHeader";
import { placeHref, usePlaceSearch } from "./placesApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };

/** Find a place by its name or any of its stops' names, whichever operator's. */
export function PlaceSearchPage() {
  const { t } = useTranslation();
  const [text, setText] = useUrlState<string>("q", "");
  const deferred = useDeferredValue(text);
  const query = usePlaceSearch(deferred);
  const asked = deferred.trim().length > 0;
  const places = asked ? (query.data?.places ?? []) : [];
  return (
    <div>
      <PageHeader eyebrow={t("places.search_eyebrow")} title={t("places.search_title")} subtitle={t("places.search_subtitle")} />
      <label style={{ display: "flex", flexDirection: "column", gap: 4, maxWidth: 360, fontSize: "var(--text-sm)" }}>
        {t("places.search_label")}
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />
      </label>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {asked && query.data && places.length === 0 && <p style={MUTED}>{t("places.search_none")}</p>}
      {places.length > 0 && (
        <ul style={{ listStyle: "none", padding: 0, margin: "16px 0 0", display: "flex", flexDirection: "column", gap: 10 }}>
          {places.map((p) => (
            <li key={p.place_id}>
              <Link to={placeHref(p.place_id)}>{p.name ?? t("places.unnamed")}</Link>
              <div style={MUTED}>{t("places.search_hit", { operators: p.agencies.join(t("places.list_separator")), stops: p.stops })}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
