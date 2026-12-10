import { Suspense, lazy, useState, type CSSProperties } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAgencies } from "../../api/hooks";
import { readLastAgency } from "../../api/lastAgency";
import { DataEndContext, defaultPeriod, explicitScopeQuery, useScope } from "../../api/scope";
import { useUrlState } from "../../api/useUrlState";
import { DefinitionMetaBlock } from "../../components/DefinitionMetaBlock";
import { ErrorBanner } from "../../components/ErrorBanner";
import { ScopedAnnotations } from "../../components/ScopedAnnotations";
import { ScopeBar } from "../../components/scope/ScopeBar";
import type { ScopeApplied } from "../../components/scope/scopePhrases";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { ChunkLoading } from "../../components/RoutePlaceholders";
import { PageHeader } from "../../components/ui/PageHeader";
import { SUPPLY_DAY_TYPES, type SupplyDayType } from "../../tabs/supply/supplyApi";
import { hourLabel } from "../../tabs/supply/supplyModel";
import { fixedTenth } from "../../utils/format";
import { ObservedRow } from "./ObservedRow";
import { PlannedChart } from "./PlannedChart";
import { hourBars, serviceSummary } from "./placeChartModel";
import { corridorHref, useCorridors, type CorridorContext } from "../corridors/corridorsApi";
import { PLACE_MAP_HEIGHT } from "./placeMapModel";
import { usePlace, type PlaceResponse } from "./placesApi";

const PlaceMap = lazy(() => import("./PlaceMap").then((m) => ({ default: m.PlaceMap })));

/** The place reads the period alone; every other condition is an agency's. */
const PLACE_SCOPE_APPLIED: ScopeApplied = {
  from: true,
  to: true,
  dow: false,
  time_band: false,
  hour: false,
  service: false,
  routes: false,
  stop: false,
  dir: false,
  late: false,
  early: false,
};

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const SECTION: CSSProperties = { display: "flex", flexDirection: "column", gap: 8, marginTop: 20 };

/** The newest day any operator of the place has data for, which ends the
 *  default period when the URL states none: the place is read in the same
 *  days as the operators' own screens. When none of its operators has a data
 *  day, the last-chosen agency's stands in. The place is fetched once, in that
 *  agency's period, for its operators; the period it then settles on changes
 *  the request only when it differs. `settled` stays false until that end is
 *  known, so nothing is shown or fetched for a period about to be replaced. */
function usePlaceDataEnd(placeId: string): { end: string | null; settled: boolean } {
  const [params] = useSearchParams();
  const [dayType] = useUrlState<SupplyDayType>("day_type", "weekday", SUPPLY_DAY_TYPES);
  const [date] = useUrlState<string>("date", "");
  const agenciesQuery = useAgencies();
  const agencies = agenciesQuery.data;
  const [remembered] = useState(readLastAgency);
  const stated = new URLSearchParams(explicitScopeQuery(params.toString()));
  const statesPeriod = stated.has("from") && stated.has("to");
  const endOf = (id: number | null) => agencies?.find((a) => a.agency_id === id)?.latest_data_date ?? null;
  const rememberedEnd = endOf(remembered);
  const probe = usePlace(placeId, { date, dayType, ...defaultPeriod(rememberedEnd) }, { enabled: agencies != null && !statesPeriod });
  const operatorsKnown = probe.data != null && !probe.isPlaceholderData;
  const ends = (operatorsKnown ? probe.data.operators : []).map((o) => endOf(o.agency_id)).filter((e): e is string => e != null);
  return {
    end: ends.length > 0 ? ends.reduce((a, b) => (a > b ? a : b)) : rememberedEnd,
    settled: statesPeriod || agenciesQuery.isError || operatorsKnown || probe.isError,
  };
}

/** One place as every operator serving it plans and runs it: the planned
 *  departures by hour as a chart and, collapsed, a table, the stops on a map,
 *  then each operator's own observed figures side by side, never pooled. */
export function PlacePage() {
  const { placeId = "" } = useParams();
  const { end, settled } = usePlaceDataEnd(placeId);
  return <DataEndContext value={end}>{settled ? <PlaceView placeId={placeId} /> : <ChunkLoading />}</DataEndContext>;
}

function PlaceView({ placeId }: { placeId: string }) {
  const { t } = useTranslation();
  const [scope] = useScope();
  const [dayType, setDayType] = useUrlState<SupplyDayType>("day_type", "weekday", SUPPLY_DAY_TYPES);
  // The date whose timetables are read, carried from the supply map; the
  // server's today without one.
  const [date] = useUrlState<string>("date", "");
  const query = usePlace(placeId, { date, dayType, from: scope.from, to: scope.to });
  const place = query.data;
  const operators = new Set(place?.members.map((m) => m.agency_id)).size;
  return (
    <div>
      <PageHeader
        eyebrow={t("places.eyebrow")}
        title={place ? (place.name ?? t("places.unnamed")) : t("places.title")}
        subtitle={place ? t("places.subtitle", { stops: place.members.length, operators }) : undefined}
      />
      <ScopeBar applied={PLACE_SCOPE_APPLIED} actions={false} figures={false} />
      <p style={MUTED}>
        <Link to="/places">{t("places.search_link")}</Link>
      </p>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {place && (
        <div aria-busy={query.isPlaceholderData} style={{ opacity: query.isPlaceholderData ? 0.6 : 1 }}>
          <Planned place={place} dayType={dayType} onDayType={setDayType} />
          <section aria-label={t("places.map_label")} style={SECTION}>
            <Suspense fallback={<div style={{ height: PLACE_MAP_HEIGHT }} />}>
              <PlaceMap members={place.members} />
            </Suspense>
          </section>
          <Observed place={place} />
          <ScopedAnnotations kind="place" id={place.place_id} from={scope.from} to={scope.to} />
          <Members place={place} />
          <Corridors placeId={place.place_id} context={{ from: scope.from, to: scope.to, date, day_type: dayType }} />
        </div>
      )}
    </div>
  );
}

function Planned({
  place,
  dayType,
  onDayType,
}: {
  place: PlaceResponse;
  dayType: SupplyDayType;
  onDayType: (value: SupplyDayType) => void;
}) {
  const { t } = useTranslation();
  const readable = place.operators.filter((o) => o.planned.hours != null);
  const byOperator = new Map(readable.map((o) => [o.agency_id, new Map(o.planned.hours?.map((h) => [h.hour, h.departures]))]));
  const excluded = place.operators.filter((o) => place.combined.excluded.includes(o.agency_id));
  const nameOf = new Map(place.operators.map((o) => [o.agency_id, o.agency_name]));
  const bars = hourBars(place);
  const summary = serviceSummary(bars);
  // With one operator read, "all operators" repeats its column.
  const showAll = readable.length > 1;
  return (
    <section aria-labelledby="place-planned" style={SECTION}>
      <h2 id="place-planned">{t("places.planned.title")}</h2>
      <label style={{ display: "flex", flexDirection: "column", gap: 2, fontSize: "var(--text-sm)", maxWidth: 220 }}>
        {t("supply.day_type_label")}
        <select value={dayType} onChange={(e) => onDayType(e.target.value as SupplyDayType)}>
          {SUPPLY_DAY_TYPES.map((d) => (
            <option key={d} value={d}>
              {t(`supply.day_type.${d}`)}
            </option>
          ))}
        </select>
      </label>
      {summary == null ? (
        // An operator whose timetable cannot be read plans nothing known, so
        // "no departure" is said only of the ones that were read.
        <p style={MUTED}>{t(readable.length === 0 ? "places.planned.none_readable" : "places.planned.empty")}</p>
      ) : (
        <>
          <p data-testid="place-summary" style={{ margin: 0 }}>
            {t("places.chart.summary", {
              first: t("places.chart.hour_band", { hour: summary.firstHour }),
              last: t("places.chart.hour_band", { hour: summary.lastHour }),
              busiest: t("places.chart.hour_band", { hour: summary.busiestHour }),
              count: summary.busiestDepartures,
              interval: fixedTenth(summary.averageIntervalMin),
            })}
          </p>
          <PlannedChart place={place} bars={bars} />
          <details style={MUTED}>
            <summary>{t("places.chart.table_view")}</summary>
            <table style={SHARED_TABLE}>
              <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
                {t(showAll ? "places.planned.caption" : "places.planned.caption_single")}
              </caption>
              <thead>
                <tr>
                  <th style={th()}>{t("supply.hours.col_hour")}</th>
                  {readable.map((o) => (
                    <th key={o.agency_id} style={th({ align: "right" })}>
                      {o.agency_name}
                    </th>
                  ))}
                  {showAll && <th style={th({ align: "right" })}>{t("places.planned.col_all")}</th>}
                  <th style={th({ align: "right" })}>{t("places.planned.col_interval")}</th>
                  <th style={th({ align: "right" })}>{t("places.planned.col_longest")}</th>
                </tr>
              </thead>
              <tbody>
                {place.combined.hours.map(({ hour, departures, interval_min, longest_gap_min }) => (
                  <tr key={hour}>
                    <td style={td()}>{hourLabel(hour)}</td>
                    {readable.map((o) => (
                      <td key={o.agency_id} style={td({ align: "right" })}>
                        {byOperator.get(o.agency_id)?.get(hour) ?? 0}
                      </td>
                    ))}
                    {showAll && <td style={td({ align: "right" })}>{departures}</td>}
                    <td style={td({ align: "right" })}>{fixedTenth(interval_min)}</td>
                    <td style={td({ align: "right" })}>{longest_gap_min == null ? "—" : fixedTenth(longest_gap_min)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
      {excluded.length > 0 && (
        <ul style={{ ...MUTED, margin: 0, paddingInlineStart: 18 }}>
          {excluded.map((o) => (
            <li key={o.agency_id}>{t(`supply.status.${o.planned.status}`, { name: o.agency_name })}</li>
          ))}
        </ul>
      )}
      {place.combined.gaps_unread.length > 0 && (
        <ul data-testid="place-gaps-unread" style={{ ...MUTED, margin: 0, paddingInlineStart: 18 }}>
          {place.combined.gaps_unread.map(({ agency_id, reason }) => (
            <li key={agency_id}>
              {t(`places.planned.gaps_unread.${reason}`, { name: nameOf.get(agency_id) ?? String(agency_id) })}
            </li>
          ))}
        </ul>
      )}
      {readable.length > 0 && (
        <details style={MUTED}>
          <summary>{t("supply.timetables_read")}</summary>
          <ul style={{ margin: "2px 0 0", paddingInlineStart: 18 }}>
            {readable.map((o) => (
              <li key={o.agency_id}>
                {t("supply.typical_day", { name: o.agency_name, version: o.planned.static_version_id, day: o.planned.typical_day })}
              </li>
            ))}
          </ul>
        </details>
      )}
      {summary != null && <p style={MUTED}>{t("places.chart.summary_basis")}</p>}
      <p style={MUTED}>{t("places.planned.note")}</p>
    </section>
  );
}

function Observed({ place }: { place: PlaceResponse }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="place-observed" style={SECTION}>
      <h2 id="place-observed">{t("places.observed.title")}</h2>
      <table style={SHARED_TABLE}>
        <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
          {t("places.observed.caption")}
        </caption>
        <thead>
          <tr>
            <th style={th()}>{t("places.observed.col_operator")}</th>
            <th style={th({ align: "right" })}>{t("places.observed.col_samples")}</th>
            <th style={th({ align: "right" })}>{t("places.observed.col_on_time")}</th>
            <th style={th({ align: "right" })}>{t("places.observed.col_delay")}</th>
            <th style={th({ align: "right" })}>{t("places.observed.col_coverage")}</th>
          </tr>
        </thead>
        <tbody>
          {place.operators.map((o) => (
            <ObservedRow key={o.agency_id} label={o.agency_name} seen={o.observed} comparability={place.comparability} />
          ))}
        </tbody>
      </table>
      <p style={MUTED}>{t("places.observed.not_pooled")}</p>
      {place.operators
        .filter((o) => o.definition != null)
        .map((o) => (
          <details key={o.agency_id} style={MUTED}>
            <summary>{t("places.observed.definition", { name: o.agency_name })}</summary>
            {o.definition && <DefinitionMetaBlock definition={o.definition} />}
          </details>
        ))}
    </section>
  );
}

const byCode = new Intl.Collator(undefined, { numeric: true });

/** The platform codes that tell a row's stops apart, or null when any stop
 *  lacks one or two read as the same platform (2 and ２ included), since a
 *  partial list would hide a stop. Codes are shown as the feed writes them. */
function distinctPlatformCodes(codes: (string | null)[]): string[] | null {
  const named = codes.filter((c): c is string => c != null);
  const platforms = new Set(named.map((c) => c.normalize("NFKC")));
  if (named.length < codes.length || platforms.size < named.length) return null;
  return named.sort(byCode.compare);
}

function Members({ place }: { place: PlaceResponse }) {
  const { t } = useTranslation();
  // Stops of one operator that read alike are one row, named by their
  // platform codes where those tell them apart and counted otherwise.
  const rows = new Map<string, { operator: string; name: string; codes: (string | null)[] }>();
  for (const m of place.members) {
    const name = m.in_timetable ? (m.stop_name ?? t("places.unnamed")) : t("places.members.removed");
    const key = `${m.agency_id}\u0000${name}`;
    const row = rows.get(key);
    if (row) row.codes.push(m.platform_code);
    else rows.set(key, { operator: m.agency_name, name, codes: [m.platform_code] });
  }
  const text = ({ operator, name, codes }: { operator: string; name: string; codes: (string | null)[] }) => {
    if (codes.length === 1) return t("places.members.item", { operator, name });
    const named = distinctPlatformCodes(codes);
    if (named == null) return t("places.members.item_grouped", { operator, name, count: codes.length });
    return t("places.members.item_platforms", {
      operator,
      name,
      codes: named.join(t("places.members.platform_separator")),
    });
  };
  return (
    <section aria-labelledby="place-members" style={SECTION}>
      <h2 id="place-members">{t("places.members.title")}</h2>
      <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: "var(--text-sm)" }}>
        {[...rows.entries()].map(([key, r]) => (
          <li key={key}>{text(r)}</li>
        ))}
      </ul>
      <p style={MUTED}>{t("places.members.note")}</p>
    </section>
  );
}

/** The corridors with a point at this place, each read across its operators. */
function Corridors({ placeId, context }: { placeId: string; context: CorridorContext }) {
  const { t } = useTranslation();
  const corridors = useCorridors(placeId).data?.corridors ?? [];
  if (corridors.length === 0) return null;
  return (
    <section aria-labelledby="place-corridors" style={SECTION}>
      <h2 id="place-corridors">{t("places.corridors.title")}</h2>
      <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: "var(--text-sm)" }}>
        {corridors.map((c) => (
          <li key={c.id}>
            <Link to={corridorHref(c.id, context)}>{c.name}</Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
