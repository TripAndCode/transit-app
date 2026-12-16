import { useEffect, useEffectEvent, useState, type CSSProperties } from "react";
import { useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { explicitScopeQuery } from "../../api/scope";
import { useUrlState } from "../../api/useUrlState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { PageHeader } from "../../components/ui/PageHeader";
import { SEARCH_MAX_LENGTH, searchedText, usePlaceSearch } from "./placesApi";
import { PlaceSearchResults } from "./PlaceSearchResults";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const SEARCH_DEBOUNCE_MS = 300;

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
  // A list kept from the previous search while the next one loads says no
  // count: the count would be the previous search's.
  const settled = asked && query.data != null && !query.isPlaceholderData;
  const status = !settled
    ? null
    : places.length === 0
      ? t("places.search_none")
      : query.data?.truncated
        ? t("places.search_status_more", { shown: places.length, text: searchedText(text) })
        : t("places.search_status", { count: places.length, text: searchedText(text) });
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
      {asked && (
        <p role="status" style={{ ...MUTED, margin: "12px 0 0" }}>
          {status}
        </p>
      )}
      {places.length > 0 && (
        <>
          <p style={{ ...MUTED, margin: "2px 0 0" }}>{t("places.search_stops_note")}</p>
          <PlaceSearchResults places={places} period={period} />
        </>
      )}
    </div>
  );
}
