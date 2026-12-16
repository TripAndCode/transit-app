import { useId, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { placeHref, type PlaceContext, type PlaceHit } from "./placesApi";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const SECTION: CSSProperties = { display: "flex", flexDirection: "column", gap: 8, marginTop: 20 };

/** The places a search found: those several operators serve first, as a table
 *  that reads them side by side, then the rest under the one operator each. */
export function PlaceSearchResults({ places, period }: { places: PlaceHit[]; period: PlaceContext }) {
  const shared = places.filter((p) => p.agencies.length > 1);
  const single = places.filter((p) => p.agencies.length <= 1);
  return (
    <>
      {shared.length > 0 && <SharedPlaces places={shared} period={period} />}
      {single.length > 0 && <SingleOperatorPlaces places={single} period={period} />}
    </>
  );
}

function SharedPlaces({ places, period }: { places: PlaceHit[]; period: PlaceContext }) {
  const { t } = useTranslation();
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} style={SECTION}>
      <h2 id={titleId}>{t("places.search_shared_title")}</h2>
      <table aria-labelledby={titleId} style={SHARED_TABLE}>
        <thead>
          <tr>
            <th style={th()}>{t("places.search_col_place")}</th>
            <th style={th()}>{t("places.search_col_operators")}</th>
            <th style={th({ align: "right" })}>{t("places.search_col_stops")}</th>
          </tr>
        </thead>
        <tbody>
          {places.map((p) => (
            <tr key={p.place_id}>
              <td style={td()}>
                <Link to={placeHref(p.place_id, period)}>{p.name ?? t("places.unnamed")}</Link>
              </td>
              <td style={td()}>{p.agencies.join(t("places.list_separator"))}</td>
              <td style={td({ align: "right" })}>{p.stops}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function SingleOperatorPlaces({ places, period }: { places: PlaceHit[]; period: PlaceContext }) {
  const { t } = useTranslation();
  const titleId = useId();
  const byOperator = new Map<string, PlaceHit[]>();
  for (const p of places) {
    const operator = p.agencies[0] ?? "";
    byOperator.set(operator, [...(byOperator.get(operator) ?? []), p]);
  }
  const groups = [...byOperator.entries()].sort(([a], [b]) => a.localeCompare(b, "ja"));
  return (
    <section aria-labelledby={titleId} style={SECTION}>
      <h2 id={titleId}>{t("places.search_single_title")}</h2>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(min(240px, 100%), 1fr))",
          gap: "16px 24px",
        }}
      >
        {groups.map(([operator, hits]) => (
          <div key={operator}>
            <h3 style={{ margin: "0 0 6px", fontSize: "var(--text-base)" }}>{operator}</h3>
            <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 6 }}>
              {hits.map((p) => (
                <li key={p.place_id} style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <Link to={placeHref(p.place_id, period)}>{p.name ?? t("places.unnamed")}</Link>
                  <span style={{ ...MUTED, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
                    {t("places.search_stop_count", { count: p.stops })}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
