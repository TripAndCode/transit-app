import { Fragment, Suspense, lazy, type CSSProperties } from "react";
import { Link, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useScope } from "../../api/scope";
import type { ComparabilityThresholds } from "../../api/types";
import { useUrlState } from "../../api/useUrlState";
import { DefinitionMetaBlock } from "../../components/DefinitionMetaBlock";
import { ErrorBanner } from "../../components/ErrorBanner";
import { ScopedAnnotations } from "../../components/ScopedAnnotations";
import { ScopeBar } from "../../components/scope/ScopeBar";
import type { ScopeApplied } from "../../components/scope/scopePhrases";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { PageHeader } from "../../components/ui/PageHeader";
import { SUPPLY_DAY_TYPES, type SupplyDayType } from "../../tabs/supply/supplyApi";
import { hourLabel } from "../../tabs/supply/supplyModel";
import { EM_DASH, fixedTenth, formatDateRange } from "../../utils/format";
import { ObservedRow } from "../places/ObservedRow";
import { placeHref } from "../places/placesApi";
import { CorridorSegments } from "./CorridorSegments";
import { CorridorTrips } from "./CorridorTrips";
import {
  statusText,
  useCorridor,
  type CorridorPoint,
  type CorridorResponse,
  type Direction,
  type ServingObserved,
} from "./corridorsApi";

const CorridorMap = lazy(() => import("./CorridorMap").then((m) => ({ default: m.CorridorMap })));

/** The corridor reads the period alone; every other condition is an agency's. */
const CORRIDOR_SCOPE_APPLIED: ScopeApplied = {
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
const LIST: CSSProperties = { ...MUTED, margin: 0, paddingInlineStart: 18 };

/** One corridor as every operator serving it plans and runs it: its places
 *  in order, the trips along it by hour, the departures between each pair of
 *  neighbouring places, each operator's running time along each of them,
 *  how on time each operator's trips along it ran, then each operator's own
 *  figures at each place. */
export function CorridorPage() {
  const { t } = useTranslation();
  const { corridorId = "" } = useParams();
  const [scope] = useScope();
  const [dayType, setDayType] = useUrlState<SupplyDayType>("day_type", "weekday", SUPPLY_DAY_TYPES);
  const [date] = useUrlState<string>("date", "");
  const query = useCorridor(corridorId, { date, dayType, from: scope.from, to: scope.to });
  const corridor = query.data;
  const context = { from: scope.from, to: scope.to, date, day_type: dayType };
  return (
    <div>
      <PageHeader
        eyebrow={t("corridors.eyebrow", { range: formatDateRange(scope.from, scope.to) })}
        title={corridor ? corridor.name : t("corridors.title")}
        subtitle={corridor ? t("corridors.subtitle", { places: corridor.points.length }) : undefined}
      />
      <ScopeBar applied={CORRIDOR_SCOPE_APPLIED} actions={false} figures={false} />
      <p style={MUTED}>
        <Link to="/corridors">{t("corridors.list_link")}</Link>
      </p>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {corridor && (
        <>
          <Points corridor={corridor} context={context} />
          <Planned corridor={corridor} dayType={dayType} onDayType={setDayType} />
          <Pairs corridor={corridor} />
          <CorridorSegments corridorId={corridorId} />
          <CorridorTrips corridorId={corridorId} from={scope.from} to={scope.to} />
          <Observed corridor={corridor} />
          <ScopedAnnotations kind="corridor" id={corridorId} from={scope.from} to={scope.to} />
        </>
      )}
    </div>
  );
}

function pointName(point: CorridorPoint | undefined, t: (key: string) => string): string {
  return point?.name ?? t("places.unnamed");
}

function Points({ corridor, context }: { corridor: CorridorResponse; context: Record<string, string> }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="corridor-points" style={SECTION}>
      <h2 id="corridor-points">{t("corridors.points.title")}</h2>
      <ol style={{ margin: 0, paddingInlineStart: 22, fontSize: "var(--text-sm)" }}>
        {corridor.points.map((p) => (
          <li key={p.position}>
            {p.place_id ? <Link to={placeHref(p.place_id, context)}>{pointName(p, t)}</Link> : t("corridors.points.unresolved")}
            {p.state === "merged" && <span style={MUTED}> {t("corridors.points.merged")}</span>}
            {p.state === "repeated" && <span style={MUTED}> {t("corridors.points.repeated")}</span>}
          </li>
        ))}
      </ol>
      <Suspense fallback={null}>
        <CorridorMap points={corridor.points} />
      </Suspense>
      <p style={MUTED}>{t("corridors.points.note", { k: corridor.min_consecutive_places })}</p>
    </section>
  );
}

function Planned({
  corridor,
  dayType,
  onDayType,
}: {
  corridor: CorridorResponse;
  dayType: SupplyDayType;
  onDayType: (value: SupplyDayType) => void;
}) {
  const { t } = useTranslation();
  const readable = corridor.operators.filter((o) => o.planned.hours != null);
  const byOperator = new Map(readable.map((o) => [o.agency_id, new Map(o.planned.hours?.map((h) => [h.hour, h.trips]))]));
  const excluded = corridor.operators.filter((o) => corridor.combined.excluded.includes(o.agency_id));
  return (
    <section aria-labelledby="corridor-planned" style={SECTION}>
      <h2 id="corridor-planned">{t("corridors.planned.title")}</h2>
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
      {/* "No trip" is said only on a count of trips read as zero: a trip with
          no time on its stretch counts in no hour. */}
      {readable.length === 0 ? (
        <p style={MUTED}>{t("corridors.planned.none_readable")}</p>
      ) : corridor.combined.trips === 0 ? (
        <p style={MUTED}>{t("corridors.planned.empty")}</p>
      ) : corridor.combined.hours.length === 0 ? null : (
        <table style={SHARED_TABLE}>
          <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>{t("corridors.planned.caption")}</caption>
          <thead>
            <tr>
              <th style={th()}>{t("supply.hours.col_hour")}</th>
              {readable.map((o) => (
                <th key={o.agency_id} style={th({ align: "right" })}>
                  {o.agency_name}
                </th>
              ))}
              <th style={th({ align: "right" })}>{t("places.planned.col_all")}</th>
            </tr>
          </thead>
          <tbody>
            {corridor.combined.hours.map(({ hour, trips }) => (
              <tr key={hour}>
                <td style={td()}>{hourLabel(hour)}</td>
                {readable.map((o) => (
                  <td key={o.agency_id} style={td({ align: "right" })}>
                    {byOperator.get(o.agency_id)?.get(hour) ?? 0}
                  </td>
                ))}
                <td style={td({ align: "right" })}>{trips}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ul style={LIST}>
        {readable.map((o) => (
          <li key={o.agency_id}>
            {t("corridors.planned.operator", {
              name: o.agency_name,
              trips: o.planned.trips,
              routes: o.planned.routes?.length ? o.planned.routes.join(t("places.list_separator")) : EM_DASH,
            })}
            {(o.planned.untimed ?? 0) > 0 && ` ${t("corridors.planned.untimed", { count: o.planned.untimed ?? 0 })}`}
          </li>
        ))}
        {excluded.map((o) => (
          <li key={o.agency_id}>{statusText(o.planned.status, o.agency_name, t)}</li>
        ))}
      </ul>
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
      <p style={MUTED}>{t("corridors.planned.note")}</p>
    </section>
  );
}

const DIRECTIONS: readonly Direction[] = ["forward", "reverse"];

function Pairs({ corridor }: { corridor: CorridorResponse }) {
  const { t } = useTranslation();
  const choices = corridor.pairs.flatMap((_, i) => DIRECTIONS.map((d) => `${i}:${d}`));
  const [chosen, setChosen] = useUrlState<string>("pair", choices[0] ?? "", choices);
  if (corridor.pairs.length === 0) {
    return (
      <section aria-labelledby="corridor-pairs" style={SECTION}>
        <h2 id="corridor-pairs">{t("corridors.pairs.title")}</h2>
        <p style={MUTED}>{t("corridors.pairs.none")}</p>
      </section>
    );
  }
  const [index, direction] = chosen.split(":") as [string, Direction];
  const pair = corridor.pairs[Number(index)];
  const name = (position: number) => pointName(corridor.points[position], t);
  const label = (p: (typeof corridor.pairs)[number], d: Direction) =>
    d === "forward"
      ? t("corridors.pairs.option", { from: name(p.from_position), to: name(p.to_position) })
      : t("corridors.pairs.option", { from: name(p.to_position), to: name(p.from_position) });
  const plan = pair.directions[direction];
  // Passes with no time on this stretch count in no hour.
  const untimedPasses = plan.departures == null ? 0 : plan.departures - plan.hours.reduce((n, h) => n + h.departures, 0);
  const names = new Map(corridor.operators.map((o) => [o.agency_id, o.agency_name]));
  const byOperator = new Map(plan.operators.map((o) => [o.agency_id, new Map(o.hours.map((h) => [h.hour, h.departures]))]));
  return (
    <section aria-labelledby="corridor-pairs" style={SECTION}>
      <h2 id="corridor-pairs">{t("corridors.pairs.title")}</h2>
      <label style={{ display: "flex", flexDirection: "column", gap: 2, fontSize: "var(--text-sm)", maxWidth: 360 }}>
        {t("corridors.pairs.label")}
        <select value={chosen} onChange={(e) => setChosen(e.target.value)}>
          {corridor.pairs.map((p, i) =>
            DIRECTIONS.map((d) => (
              <option key={`${i}:${d}`} value={`${i}:${d}`}>
                {label(p, d)}
              </option>
            )),
          )}
        </select>
      </label>
      {/* An operator whose timetable cannot be read plans nothing known, so
          "no departure" is said only of a count read as zero. */}
      {plan.departures == null ? (
        <p style={MUTED}>{t("corridors.planned.none_readable")}</p>
      ) : plan.departures === 0 ? (
        <p style={MUTED}>{t("corridors.pairs.empty")}</p>
      ) : plan.hours.length === 0 ? null : (
        <table style={SHARED_TABLE}>
          <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
            {t("corridors.pairs.caption", { pair: label(pair, direction) })}
          </caption>
          <thead>
            <tr>
              <th style={th()}>{t("supply.hours.col_hour")}</th>
              {plan.operators.map((o) => (
                <th key={o.agency_id} style={th({ align: "right" })}>
                  {names.get(o.agency_id)}
                </th>
              ))}
              <th style={th({ align: "right" })}>{t("places.planned.col_all")}</th>
              <th style={th({ align: "right" })}>{t("places.planned.col_interval")}</th>
              <th style={th({ align: "right" })}>{t("corridors.pairs.col_longest")}</th>
            </tr>
          </thead>
          <tbody>
            {plan.hours.map((h) => (
              <tr key={h.hour}>
                <td style={td()}>{hourLabel(h.hour)}</td>
                {plan.operators.map((o) => (
                  <td key={o.agency_id} style={td({ align: "right" })}>
                    {byOperator.get(o.agency_id)?.get(h.hour) ?? 0}
                  </td>
                ))}
                <td style={td({ align: "right" })}>{h.departures}</td>
                <td style={td({ align: "right" })}>{fixedTenth(h.interval_min)}</td>
                <td style={td({ align: "right" })}>{h.longest_gap_min == null ? EM_DASH : fixedTenth(h.longest_gap_min)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {untimedPasses > 0 && <p style={MUTED}>{t("corridors.pairs.untimed", { count: untimedPasses })}</p>}
      {plan.not_read.length > 0 && (
        <div style={MUTED}>
          {t("corridors.pairs.not_read")}
          <ul style={{ margin: "2px 0 0", paddingInlineStart: 18 }}>
            {plan.not_read.map((o) => (
              <li key={o.agency_id}>{statusText(o.status, o.agency_name, t)}</li>
            ))}
          </ul>
        </div>
      )}
      {plan.run_min_median != null && (
        <p style={MUTED}>
          {t("corridors.pairs.running", {
            minutes: fixedTenth(plan.run_min_median),
            operators: plan.operators
              .filter((o) => o.run_min_median != null)
              .map((o) => t("corridors.pairs.running_operator", { name: names.get(o.agency_id), minutes: fixedTenth(o.run_min_median ?? 0) }))
              .join(t("places.list_separator")),
          })}
        </p>
      )}
      <p style={MUTED}>{t("corridors.pairs.note")}</p>
    </section>
  );
}

const SERVING_LABEL: CSSProperties = { paddingInlineStart: 16 };

/** The figures of the routes an operator's serving trips run on, under its
 *  row of the place's own figures. */
function ServingRow({ serving, comparability }: { serving: ServingObserved; comparability: ComparabilityThresholds }) {
  const { t } = useTranslation();
  if (serving.observed == null) {
    return (
      <tr>
        <td colSpan={5} style={{ ...td(), ...MUTED, ...SERVING_LABEL }}>
          {t("corridors.observed.serving_no_route")}
        </td>
      </tr>
    );
  }
  const label = (
    <span style={{ display: "block", ...SERVING_LABEL }}>
      {t("corridors.observed.serving_row")}
      <span style={{ display: "block", ...MUTED }}>{serving.routes.join(t("places.list_separator"))}</span>
      {serving.uncounted_days > 0 && (
        <span style={{ display: "block", ...MUTED }}>
          {t("corridors.observed.serving_uncounted", { count: serving.uncounted_days })}
        </span>
      )}
    </span>
  );
  return <ObservedRow label={label} seen={serving.observed} comparability={comparability} />;
}

function Observed({ corridor }: { corridor: CorridorResponse }) {
  const { t } = useTranslation();
  const rows = corridor.observed.filter((p) => p.operators.length > 0);
  return (
    <section aria-labelledby="corridor-observed" style={SECTION}>
      <h2 id="corridor-observed">{t("corridors.observed.title")}</h2>
      {rows.length === 0 ? (
        <p style={MUTED}>{t("corridors.observed.none")}</p>
      ) : (
        <table style={SHARED_TABLE}>
          <caption style={{ ...MUTED, textAlign: "left", paddingBottom: 4 }}>
            {t("corridors.observed.caption", { range: formatDateRange(corridor.from, corridor.to) })}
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
          {rows.map((place) => (
            <tbody key={place.position}>
              <tr>
                <th colSpan={5} scope="rowgroup" style={{ ...th(), textAlign: "left" }}>
                  {pointName(corridor.points[place.position], t)}
                </th>
              </tr>
              {place.operators.map((o) => (
                <Fragment key={o.agency_id}>
                  <ObservedRow label={o.agency_name} seen={o.observed} comparability={corridor.comparability} />
                  <ServingRow serving={o.serving} comparability={corridor.comparability} />
                </Fragment>
              ))}
            </tbody>
          ))}
        </table>
      )}
      {corridor.observed.some((p) => p.not_read.length > 0) && (
        <div style={MUTED}>
          {t("corridors.observed.not_read")}
          <ul style={{ margin: "2px 0 0", paddingInlineStart: 18 }}>
            {corridor.observed.flatMap((p) =>
              p.not_read.map((o) => (
                <li key={`${p.position}:${o.agency_id}`}>
                  {t("corridors.observed.not_read_item", {
                    place: pointName(corridor.points[p.position], t),
                    reason: statusText(o.status, o.agency_name, t),
                  })}
                </li>
              )),
            )}
          </ul>
        </div>
      )}
      <p style={MUTED}>{t("corridors.observed.note")}</p>
      <p style={MUTED}>{t("places.observed.not_pooled")}</p>
      {corridor.operators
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
