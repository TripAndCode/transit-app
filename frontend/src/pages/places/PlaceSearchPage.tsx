import { useEffect, useEffectEvent, useState, type CSSProperties } from "react";
import { Link, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { explicitScopeQuery } from "../../api/scope";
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
  // composed in an input method is not asked for at all. A draft belongs to
  // the URL text it was typed against: a navigation to another one, such as
  // the sidebar's link or Back, drops it and the box shows the URL's.
  const [draft, setDraft] = useState<{ base: string; value: string } | null>(null);
  const [composing, setComposing] = useState(false);
  const typed = draft != null && draft.base === text ? draft.value : null;
  const pending = typed != null && typed.trim() !== text ? typed : null;
  const commit = useEffectEvent((value: string) => {
    const settled = value.trim();
    setText(settled);
    setDraft({ base: settled, value });
  });
  useEffect(() => {
    if (pending == null || composing) return;
    const id = setTimeout(() => commit(pending), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(id);
  }, [pending, composing]);
  // Only a period the URL states outright is passed on: a default period
  // would pin the place to days the app's other screens are not showing.
  const stated = new URLSearchParams(explicitScopeQuery(useLocation().search));
  const period = { from: stated.get("from") ?? undefined, to: stated.get("to") ?? undefined };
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
          value={typed ?? text}
          maxLength={SEARCH_MAX_LENGTH}
          onChange={(e) => setDraft({ base: text, value: e.target.value })}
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
              <Link to={placeHref(p.place_id, period)}>{p.name ?? t("places.unnamed")}</Link>
              <div style={MUTED}>{t("places.search_hit", { operators: p.agencies.join(t("places.list_separator")), stops: p.stops })}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
