import { useEffect, useEffectEvent, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useUrlState } from "../../api/useUrlState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { PageHeader } from "../../components/ui/PageHeader";
import { placeHref, usePlaceSearch } from "./placesApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const SEARCH_DEBOUNCE_MS = 300;
/** The API's limit on the text searched for. */
const SEARCH_MAX_LENGTH = 64;

/** Find a place by its name or any of its stops' names, whichever operator's. */
export function PlaceSearchPage() {
  const { t } = useTranslation();
  const [text, setText] = useUrlState<string>("q", "");
  // What the reader is typing, asked for once it settles; a word still being
  // composed in an input method is not asked for at all.
  const [draft, setDraft] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const commit = useEffectEvent((value: string) => setText(value.trim()));
  useEffect(() => {
    if (draft == null || composing) return;
    const id = setTimeout(() => commit(draft), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [draft, composing]);
  const query = usePlaceSearch(text);
  const asked = text.trim().length > 0;
  const places = asked ? (query.data?.places ?? []) : [];
  return (
    <div>
      <PageHeader eyebrow={t("places.search_eyebrow")} title={t("places.search_title")} subtitle={t("places.search_subtitle")} />
      <label style={{ display: "flex", flexDirection: "column", gap: 4, maxWidth: 360, fontSize: "var(--text-sm)" }}>
        {t("places.search_label")}
        <input
          type="search"
          value={draft ?? text}
          maxLength={SEARCH_MAX_LENGTH}
          onChange={(e) => setDraft(e.target.value)}
          onCompositionStart={() => setComposing(true)}
          onCompositionEnd={() => setComposing(false)}
          autoComplete="off"
        />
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
