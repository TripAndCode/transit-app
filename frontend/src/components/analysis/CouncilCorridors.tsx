import { useId, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import type { ComparabilityThresholds, CouncilCorridor, CouncilCorridors as Section } from "../../api/types";
import { corridorHref, statusText, type CorridorPoint } from "../../pages/corridors/corridorsApi";
import { ObservedRow } from "../../pages/places/ObservedRow";
import { fixedTenth, formatNumber } from "../../utils/format";
import { DefinitionMetaBlock } from "../DefinitionMetaBlock";
import { SHARED_TABLE, td, th } from "../tableStyles";
import type { CouncilMark } from "../snapshotCompare";

const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const LIST: CSSProperties = { ...MUTED, margin: "2px 0 0", paddingInlineStart: 18 };
const CAPTION: CSSProperties = { ...MUTED, textAlign: "left", paddingBottom: 4 };
const MARK_KEYS = {
  changed: "snapshot.compare.corridor_changed",
  snapshot: "snapshot.compare.only_snapshot",
  today: "snapshot.compare.only_today",
} as const;

function placeName(point: CorridorPoint | undefined, t: TFunction): string {
  return point?.name ?? t("corridors.points.unresolved");
}

function count(n: number | null, t: TFunction): string {
  return n == null ? t("reports.council.corridors.unknown") : formatNumber(n);
}

function Corridor({
  corridor,
  context,
  comparability,
  mark,
}: {
  corridor: CouncilCorridor;
  context: Record<string, string>;
  comparability: ComparabilityThresholds;
  mark?: CouncilMark;
}) {
  const { t } = useTranslation();
  const at = new Map(corridor.points.map((p) => [p.position, p]));
  const unread = corridor.planned.flatMap((day) => day.not_read.map((o) => ({ day: day.day_type, ...o })));
  return (
    <div className="council-corridors__corridor">
      <h4 style={{ margin: "12px 0 2px" }}>
        <Link to={corridorHref(corridor.id, context)}>{corridor.name}</Link>
      </h4>
      {mark && (
        <span className="caveat-badge">
          {t(MARK_KEYS[mark])}
        </span>
      )}
      <p style={{ ...MUTED, margin: 0 }}>{corridor.points.map((p) => placeName(p, t)).join(t("corridors.arrow"))}</p>
      {corridor.broken && <p style={MUTED}>{t("reports.council.corridors.broken")}</p>}
      <table style={SHARED_TABLE}>
        <caption style={CAPTION}>{t("reports.council.corridors.planned_caption")}</caption>
        <thead>
          <tr>
            <th style={th()}>{t("reports.council.corridors.col_day_type")}</th>
            <th style={th({ align: "right" })}>{t("reports.council.corridors.col_all")}</th>
            <th style={th({ align: "right" })}>{t("reports.council.corridors.col_own")}</th>
            <th style={th({ align: "right" })}>{t("reports.council.corridors.col_share")}</th>
          </tr>
        </thead>
        <tbody>
          {corridor.planned.map((day) => (
            <tr key={day.day_type}>
              <td style={td()}>{t(`supply.day_type.${day.day_type}`)}</td>
              <td style={td({ align: "right" })}>{count(day.trips, t)}</td>
              <td style={td({ align: "right" })}>{count(day.own_trips, t)}</td>
              <td style={td({ align: "right" })}>{day.own_share_pct == null ? "" : `${fixedTenth(day.own_share_pct)}%`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {unread.length > 0 && (
        <div style={MUTED}>
          {t("reports.council.corridors.not_read")}
          <ul style={LIST}>
            {unread.map((o) => (
              <li key={`${o.day}:${o.agency_id}`}>
                {t("reports.council.corridors.not_read_item", {
                  day: t(`supply.day_type.${o.day}`),
                  reason: statusText(o.status, o.agency_name, t),
                })}
              </li>
            ))}
          </ul>
        </div>
      )}
      {corridor.observed.length === 0 ? (
        <p style={MUTED}>{t("reports.council.corridors.no_place")}</p>
      ) : (
        <table style={SHARED_TABLE}>
          <caption style={CAPTION}>{t("reports.council.corridors.observed_caption")}</caption>
          <thead>
            <tr>
              <th style={th()}>{t("reports.council.corridors.col_place")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_samples")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_on_time")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_delay")}</th>
              <th style={th({ align: "right" })}>{t("places.observed.col_coverage")}</th>
            </tr>
          </thead>
          <tbody>
            {corridor.observed.map((row) => (
              <ObservedRow key={row.position} label={placeName(at.get(row.position), t)} seen={row.observed} comparability={comparability} />
            ))}
          </tbody>
        </table>
      )}
      <p style={MUTED}>
        {corridor.others.length > 0
          ? t("reports.council.corridors.others", { names: corridor.others.map((o) => o.agency_name).join(t("places.list_separator")) })
          : t("reports.council.corridors.others_none")}
      </p>
    </div>
  );
}

/** The council report's corridors: each one the agency runs along, by name
 *  as the server lists them, with every operator's planned trips together
 *  and the agency's share, the agency's own figures at each place (labelled
 *  as the corridor screen labels them), and the other operators by name
 *  alone. A section that could not be read says so, never that there is no
 *  corridor. `period` is the report's dates, carried to the corridor's
 *  screen. */
export function CouncilCorridors({ section, period, marks, side, title }: {
  section: Section;
  period: { from?: string; to?: string };
  marks?: ReadonlyMap<number, CouncilMark>;
  side?: CouncilMark;
  title?: string;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const context = { ...(period.from ? { from: period.from } : {}), ...(period.to ? { to: period.to } : {}), date: section.date };
  const corridors = section.corridors;
  return (
    <section className="council-corridors" aria-labelledby={titleId}>
      <h3 id={titleId}>{title ?? t("reports.council.corridors.title")}</h3>
      {side && <span className="caveat-badge">{t(MARK_KEYS[side])}</span>}
      {corridors == null ? (
        <p>{t("reports.council.corridors.unavailable")}</p>
      ) : corridors.length === 0 ? (
        <p>{t("reports.council.corridors.none", { k: section.min_consecutive_places })}</p>
      ) : (
        <>
          <p style={MUTED}>{t("reports.council.corridors.basis", { date: section.date })}</p>
          {corridors.map((c) => (
            <Corridor key={c.id} corridor={c} context={context} comparability={section.comparability} mark={marks?.get(c.id)} />
          ))}
          <p style={MUTED}>{t("reports.council.corridors.planned_note")}</p>
          <p style={MUTED}>{t("reports.council.corridors.observed_note")}</p>
          <p style={MUTED}>{t("reports.council.corridors.definition_note")}</p>
          <p style={MUTED}>{t("reports.council.corridors.not_pooled")}</p>
          {section.definition && (
            <details style={MUTED}>
              <summary>{t("reports.council.corridors.definition")}</summary>
              <DefinitionMetaBlock definition={section.definition} />
            </details>
          )}
        </>
      )}
    </section>
  );
}
