/**
 * Bus Town — replays one past service day of one agency's buses, gliding
 * between the stops they were actually observed at, coloured by how late
 * they were there. A schematic, not a map, filed under Live in the rail:
 * its header leads up to Live, and the Live map links back down to it.
 */
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ChevronLeft, Pause, Play } from "lucide-react";

import { useAgencies, useStopBounds } from "../../api/hooks";
import { useAgencyId } from "../../api/useAgencyId";
import { destHref } from "../../routes/destinations";
import { useScreenQuery, withQuery } from "../../api/screenScope";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { AsyncSection } from "../../components/AsyncSection";
import { Card } from "../../components/ui/Card";
import { EmptyState } from "../../components/EmptyState";
import { PageHeader } from "../../components/ui/PageHeader";
import { ScopeBar } from "../../components/scope/ScopeBar";
import type { ScopeApplied } from "../../components/scope/scopePhrases";
import { DelayScaleLegend } from "../../components/charts/DelayScaleLegend";
import { formatDate, formatMinutes } from "../../utils/format";
import { useBusTownReplay, type BusTownReplay } from "./useBusTownReplay";
import { useBusTownPlayback } from "./useBusTownPlayback";
import { BusTownHourStrip } from "./BusTownHourStrip";
import { BusTownObservedHours } from "./BusTownObservedHours";
import { boundsFromPoints, formatServiceClock, onTimeCount, positionsAt, slowestRoute } from "./busTownModel";
import "../../styles/scrubber.css";
import "./busTown.css";

/** Simulated seconds that pass per real second, at each speed pill. Framed
 *  as minutes-of-the-day-per-second so a reader can picture the pace
 *  without needing to know the window width in hours. */
const SPEEDS = [60, 180, 360] as const;
const DEFAULT_SPEED_INDEX = 1;

/** The replay reads one picked day and nothing else from the scope, so no
 *  field counts as used; the four conditions a reader might expect to cut it
 *  are locked instead, which says so rather than hiding them. */
const BUS_TOWN_APPLIED: ScopeApplied = {
  from: false,
  to: false,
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

function SpeedPills({ speed, onChange, t }: { speed: number; onChange: (speed: number) => void; t: ReturnType<typeof useTranslation>["t"] }) {
  return (
    <div className="bus-town-speeds" role="group" aria-label={t("busTown.speed_group_aria")}>
      {SPEEDS.map((option) => {
        const minutesPerSecond = option / 60;
        return (
          <button
            key={option}
            type="button"
            className="bus-town-speed-pill"
            aria-pressed={speed === option}
            aria-label={t("busTown.speed_aria", { minutesPerSecond })}
            onClick={() => onChange(option)}
          >
            {t("busTown.speed_label", { minutesPerSecond })}
          </button>
        );
      })}
    </div>
  );
}

function DayPicker({ replay, current, onChange, t }: {
  replay: BusTownReplay;
  current: string | null;
  onChange: (date: string) => void;
  t: ReturnType<typeof useTranslation>["t"];
}) {
  const headingId = useId();
  if (replay.availableDates.length === 0) return null;
  return (
    <section className="bus-town-days" aria-labelledby={headingId}>
      <h2 id={headingId}>{t("busTown.day_heading")}</h2>
      <p className="bus-town-days-hint">{t("busTown.day_hint", { count: replay.availableDates.length })}</p>
      <div className="bus-town-day-pills" role="group" aria-labelledby={headingId}>
        {replay.availableDates.map((date) => (
          <button
            key={date}
            type="button"
            className="bus-town-day-pill"
            aria-pressed={date === current}
            onClick={() => onChange(date)}
          >
            {formatDate(date, { year: false, weekday: true })}
          </button>
        ))}
      </div>
    </section>
  );
}

/** A day the aggregates know but the raw records no longer hold: say so,
 *  show what each hour still counts, and point to the screen that reads it. */
function Unreplayable({ date, hours, agencyId, t }: {
  date: string;
  hours: BusTownReplay["departuresByHour"];
  agencyId: number | null;
  t: ReturnType<typeof useTranslation>["t"];
}) {
  const { data: agencies } = useAgencies();
  const agencyName = agencies?.find((a) => a.agency_id === agencyId)?.agency_name;
  const dayLabel = formatDate(date, { year: false, weekday: true });
  const hasHours = hours.some((h) => h.departures > 0);
  return (
    <section className="bus-town-unreplayable">
      <h2>{t("busTown.unreplayable_title", { day: dayLabel })}</h2>
      <p>{t(hasHours ? "busTown.unreplayable_body" : "busTown.unreplayable_body_no_hours")}</p>
      {hasHours && agencyId != null && (
        <Link className="btn btn--secondary btn--sm" to={destHref(agencyId, "time", "", { from: date, to: date })}>
          {t("busTown.unreplayable_link")}
        </Link>
      )}
      <BusTownObservedHours hours={hours} dayLabel={dayLabel} agencyName={agencyName} />
    </section>
  );
}

/**
 * A thin wrapper so `key={agencyId}` remounts the stateful inner page on an
 * agency switch — `useAgencyId` is reactive but the same route element, so
 * without a remount the previous agency's picked date, playhead and speed
 * would otherwise survive into the new agency's replay request.
 */
export function BusTownPage() {
  const agencyId = useAgencyId();
  return <BusTownPageForAgency key={agencyId ?? "none"} agencyId={agencyId} />;
}

function BusTownPageForAgency({ agencyId }: { agencyId: number | null }) {
  const { t } = useTranslation();
  const screenQuery = useScreenQuery();
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [speed, setSpeed] = useState<number>(SPEEDS[DEFAULT_SPEED_INDEX]);
  /** Null follows the day's own default start (`firstDepartureStart`). */
  const [sec, setSec] = useState<number | null>(null);

  const replay = useBusTownReplay(agencyId, selectedDate, sec, speed);

  function handleDayChange(date: string) {
    setSelectedDate(date);
    setSec(null);
  }
  const stopBoundsQuery = useStopBounds(agencyId);
  const bounds = stopBoundsQuery.data ?? boundsFromPoints(replay.stopPoints);
  const playhead = replay.playhead;

  const playback = useBusTownPlayback({
    model: replay.model,
    stopPoints: replay.stopPoints,
    stopPairs: replay.stopPairs,
    bounds,
    minSec: replay.minSec,
    maxSec: replay.maxSec,
    speed,
    autoplay: !reducedMotion,
    sec: playhead,
    setSec,
    dayKey: selectedDate,
  });

  const buses = positionsAt(replay.model, playhead);
  const onTime = onTimeCount(buses);
  const slowest = slowestRoute(replay.trips, replay.routeNames);

  const data = replay.loaded ? replay : undefined;
  const shownDay = selectedDate ?? replay.date;

  return (
    <div className="bus-town-page">
      <ScopeBar
        applied={BUS_TOWN_APPLIED}
        actions={false}
        figures={false}
        screen={{
          scope: {
            ...(shownDay != null ? { from: shownDay, to: shownDay } : {}),
            dow: "all",
            time_band: "all",
            hour: null,
            routes: [],
          },
          locked: { keys: ["period", "days", "time", "routes"], reason: t("busTown.scope_locked") },
          labels: shownDay == null ? { period: t(replay.loading ? "common.loading" : "busTown.period_none") } : undefined,
        }}
      />
      <PageHeader
        eyebrow={
          agencyId != null ? (
            <Link className="bus-town-up-link" to={withQuery(`/agencies/${agencyId}/live`, screenQuery(agencyId, "live"))}>
              <ChevronLeft size={14} aria-hidden="true" />
              {t("nav.live")}
            </Link>
          ) : undefined
        }
        title={t("nav.bus-town")}
        subtitle={t("busTown.subtitle")}
      />
      <DayPicker replay={replay} current={shownDay} onChange={handleDayChange} t={t} />

      <AsyncSection
        loading={replay.loading}
        error={replay.error}
        data={data}
        hasContent={(d) => d.model.size > 0}
        empty={
          replay.date != null && replay.originHour == null ? (
            <Unreplayable date={replay.date} hours={replay.departuresByHour} agencyId={agencyId} t={t} />
          ) : (
            <EmptyState title={t("busTown.empty_title")} hint={t("busTown.empty_hint")} />
          )
        }
      >
        {() => (
          <div className="bus-town-layout">
            <div className="bus-town-stage">
              <div className="bus-town-canvas-frame">
                <canvas ref={playback.canvasRef} className="bus-town-canvas" role="img" aria-label={t("busTown.canvas_aria")} />
                <span className="bus-town-clock num" aria-hidden="true">
                  {formatServiceClock(playhead)}
                </span>
              </div>
              <div className="bus-town-controls">
                <button
                  type="button"
                  className="bus-town-play-button"
                  aria-pressed={playback.playing}
                  aria-label={playback.playing ? t("busTown.pause") : t("busTown.play")}
                  onClick={() => (playback.playing ? playback.pause() : playback.play())}
                >
                  {playback.playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                </button>
                <div className="bus-town-scrub">
                  <input
                    type="range"
                    className="scrub-input"
                    min={replay.minSec}
                    max={replay.maxSec}
                    step={60}
                    value={playhead}
                    aria-label={t("busTown.scrubber_aria")}
                    aria-valuetext={formatServiceClock(playhead)}
                    onChange={(event) => playback.seek(Number(event.target.value))}
                  />
                  <BusTownHourStrip
                    hours={replay.departuresByHour}
                    startHour={replay.minSec / 3600}
                    endHour={replay.maxSec / 3600}
                    playheadSec={playhead}
                    t={t}
                  />
                </div>
                <SpeedPills speed={speed} onChange={setSpeed} t={t} />
              </div>
              <div className="bus-town-legend">
                <DelayScaleLegend />
              </div>
              <p className="bus-town-estimate-note">{t("busTown.estimate_note")}</p>
            </div>

            <div className="bus-town-cards">
              <Card className="bus-town-card">
                <h2>{t("busTown.on_time_title")}</h2>
                {onTime.total === 0 ? (
                  <p>{t("busTown.on_time_empty")}</p>
                ) : (
                  <p className="num">{t("busTown.on_time_value", { onTime: onTime.onTime, total: onTime.total })}</p>
                )}
              </Card>
              <Card className="bus-town-card">
                <h2>{t("busTown.slowest_route_title")}</h2>
                {slowest == null ? (
                  <p>{t("busTown.slowest_route_empty")}</p>
                ) : (
                  <p>{t("busTown.slowest_route_value", { route: slowest.name, delay: formatMinutes(slowest.meanDelayMin) })}</p>
                )}
              </Card>
              <Card className="bus-town-card">
                <h2>{t("busTown.how_it_works_title")}</h2>
                <p>{t("busTown.how_it_works_body")}</p>
              </Card>
            </div>
          </div>
        )}
      </AsyncSection>
    </div>
  );
}
