import { useEffect, useEffectEvent, useRef, useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { LayerSpecification } from "maplibre-gl";
import { apiUrl } from "../../api/client";
import { useStopBounds } from "../../api/hooks";
import type { StopBounds } from "../../api/types";
import { useAgencyId } from "../../api/useAgencyId";
import { useCapabilityTier } from "../../api/useCapabilityTier";
import { useIsAdmin } from "../../api/useIsAdmin";
import { BasicFeedState } from "../../components/analysis/BasicFeedState";
import { CsvLink } from "../../components/analysis/CsvLink";
import { DelayScaleLegend } from "../../components/charts/DelayScaleLegend";
import { segmentRuntimeNotShown } from "../../components/analysis/notShown";
import { EmptyState } from "../../components/EmptyState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { InlineSparkline } from "../../components/InlineSparkline";
import { SHARED_TABLE, td, th } from "../../components/tableStyles";
import { buildStyle, getMapStyleOverride, JAPAN_VIEW, readMapStylePref } from "../../styles/mapStyle";
import { delayRampStops, mutedColorResolved } from "../../styles/tokens";
import { useThemeSignal } from "../../styles/theme";
import { EM_DASH, formatDate, formatNumber } from "../../utils/format";
import { createSafeMap } from "../map/createSafeMap";
import { repaintLayer } from "../map/repaintLayer";
import { whenStyleReady } from "../map/styleReady";
import type { Band } from "../../api/timeBands";
import { buildTimeBandOptions } from "../../components/timeBandOptions";
import {
  SLOW_ZONE_DAY_TYPES,
  useSlowZones,
  type SegmentWeek,
  type SlowZonesResponse,
  type SlowZoneDayType,
  type SlowZoneSegmentData,
} from "./slowZonesApi";
import {
  observedExcess,
  segmentBounds,
  segmentFeatures,
  segmentKey,
  slowZoneSegments,
  streakFillsWindow,
} from "./slowZonesModel";

const SOURCE = "slow-segments";
const LAYER = "slow-segments-lines";
// A segment observed too little that week: a thin, faded neutral line, so it
// never reads as a step of the ramp.
const FEW_OPACITY = 0.45;
const FEW_WIDTH = 1.5;
const LINE_WIDTH = 2.5;
const SLOW_ZONE_WIDTH = 5;

type LinePaint = NonNullable<Extract<LayerSpecification, { type: "line" }>["paint"]>;

/** The newest week's excess on the delay ramp, the same steps and colours as
 *  every other delay view; a slow zone is drawn wider rather than in another
 *  hue. */
function linePaint(): LinePaint {
  return {
    "line-color": ["case", ["get", "measured"], ["step", ["get", "excess_min"], ...delayRampStops()], mutedColorResolved()],
    "line-width": ["case", ["get", "slow"], SLOW_ZONE_WIDTH, ["get", "measured"], LINE_WIDTH, FEW_WIDTH],
    "line-opacity": ["case", ["get", "measured"], 1, FEW_OPACITY],
  };
}

const CONTROL_ROW: CSSProperties = { display: "flex", flexWrap: "wrap", gap: 12, alignItems: "end", marginBottom: 10 };
const FIELD: CSSProperties = { display: "flex", flexDirection: "column", gap: 2, fontSize: "var(--text-sm)" };
const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)" };
const LINK_BUTTON: CSSProperties = {
  padding: 0,
  border: "none",
  background: "none",
  color: "var(--accent-strong)",
  font: "inherit",
  textAlign: "left",
  cursor: "pointer",
};

function seconds(value: number | null | undefined): string {
  return value == null ? EM_DASH : formatNumber(Math.round(value));
}

function oneDecimal(value: number | null | undefined): string {
  return value == null ? EM_DASH : formatNumber(value, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
}

function stopPair(s: SlowZoneSegmentData): string {
  return `${s.from_stop_name ?? s.from_stop_id} → ${s.to_stop_name ?? s.to_stop_id}`;
}

/** Every segment of the agency by how far its running time exceeds the
 *  timetable in the newest complete week, and the segments that stayed slow
 *  for weeks. Feed-based estimates, listed by how long they have stayed
 *  slow, not ranked. */
export function SlowZonesView() {
  const { t } = useTranslation();
  const id = useAgencyId();
  const [band, setBand] = useState<Band>("morning");
  const [dayType, setDayType] = useState<SlowZoneDayType>("weekday");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const tier = useCapabilityTier(id);
  // A basic-data feed never has the matched running times this view rests
  // on, so no choice of day or band could fill it, and nothing is fetched.
  const queried = tier === "basic" ? null : id;
  const query = useSlowZones(queried, band, dayType);
  const isAdmin = useIsAdmin();
  const data = query.data;
  const segments = data?.segments ?? [];
  const zones = slowZoneSegments(data);
  const selected = segments.find((s) => segmentKey(s) === selectedKey);
  const hasSegments = segments.length > 0;
  const gap = data ? segmentRuntimeNotShown(t, data, tier, isAdmin) : null;

  const stopBounds = useStopBounds(queried);

  if (id == null) return null;
  if (tier === "basic") {
    return (
      <section aria-label={t("slow_zones.map_label")}>
        <BasicFeedState aid={id} titleKey="slow_zones.basic_title" />
      </section>
    );
  }
  const weeks = data?.weeks ?? [];
  const csv = new URLSearchParams({ time_band: band, day_type: dayType, format: "csv" });

  return (
    <section aria-label={t("slow_zones.map_label")} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={CONTROL_ROW}>
        <label style={FIELD}>
          {t("slow_zones.day_type_label")}
          <select value={dayType} onChange={(e) => setDayType(e.target.value as SlowZoneDayType)}>
            {SLOW_ZONE_DAY_TYPES.map((d) => (
              <option key={d} value={d}>
                {t(`slow_zones.day_type.${d}`)}
              </option>
            ))}
          </select>
        </label>
        <label style={FIELD}>
          {t("slow_zones.band_label")}
          <select value={band} onChange={(e) => setBand(e.target.value as Band)}>
            {buildTimeBandOptions(t)
              .filter((option) => option.value !== "all")
              .map(({ value, label }) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
          </select>
        </label>
        <CsvLink href={apiUrl(`/api/${id}/segments/slow-zones?${csv.toString()}`)} />
      </div>
      <p style={MUTED}>{t("slow_zones.estimate_note")}</p>
      {query.error ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {gap && <EmptyState title={gap.status} hint={gap.text} />}
      {hasSegments || !data ? (
        <SlowZonesMap data={data} fallbackBounds={stopBounds.data ?? null} onSelect={setSelectedKey} />
      ) : null}
      {data?.available && weeks.length > 0 && (
        <p style={{ fontSize: "var(--text-sm)" }}>
          {t("slow_zones.summary", {
            segments: segments.length,
            zones: zones.length,
            from: formatDate(weeks[0]),
            to: formatDate(weeks[weeks.length - 1]),
          })}
        </p>
      )}
      {selected && <SegmentDetail segment={selected} />}
      {data?.available && (
        <>
          <h2 style={{ fontSize: "var(--text-md)", margin: "8px 0 0" }}>{t("slow_zones.list_title")}</h2>
          <p style={MUTED}>
            {t("slow_zones.rule", {
              excess: data.thresholds.excess_sec,
              scheduled: data.thresholds.min_scheduled_sec,
              samples: data.thresholds.min_samples,
              weeks: data.thresholds.min_weeks,
            })}
          </p>
          {zones.length === 0 ? (
            <p style={MUTED}>{t("slow_zones.none")}</p>
          ) : (
            <SlowZoneTable zones={zones} weeks={weeks} onSelect={setSelectedKey} />
          )}
        </>
      )}
      <p style={MUTED}>{t("slow_zones.distance_note")}</p>
    </section>
  );
}

/** The segments on a map that opens on the agency's stops and reframes on
 *  the segments once there are any. */
function SlowZonesMap({
  data,
  fallbackBounds,
  onSelect,
}: {
  data: SlowZonesResponse | undefined;
  fallbackBounds: StopBounds | null;
  onSelect: (key: string | null) => void;
}) {
  const { t, i18n } = useTranslation();
  const segments = data?.segments ?? [];
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const initialLanguage = useRef(i18n.language);
  const firstStyleRun = useRef(true);
  const [failed, setFailed] = useState(false);
  const [styleEpoch, setStyleEpoch] = useState(0);
  const theme = useThemeSignal();
  const onSegmentClick = useEffectEvent((key: string | null) => onSelect(key));

  useEffect(() => {
    if (!container.current) return;
    const created = createSafeMap(
      {
        container: container.current,
        style: getMapStyleOverride() ?? buildStyle(readMapStylePref(), initialLanguage.current),
        ...JAPAN_VIEW,
      },
      () => setFailed(true),
    );
    if (!created.map) return created.cleanup;
    const instance = created.map;
    map.current = instance;
    instance.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    instance.on("click", LAYER, (event) => {
      const key = event.features?.[0]?.properties?.key;
      onSegmentClick(typeof key === "string" ? key : null);
    });
    let observer: ResizeObserver | undefined;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(() => instance.resize());
      observer.observe(container.current);
    }
    return () => {
      observer?.disconnect();
      instance.remove();
      map.current = null;
      firstStyleRun.current = true;
    };
  }, []);

  // A language change re-labels the basemap. The new style drops the
  // segments' source and layer, which the bumped epoch re-adds.
  useEffect(() => {
    const instance = map.current;
    if (!instance) return;
    if (firstStyleRun.current) {
      firstStyleRun.current = false;
      return;
    }
    if (getMapStyleOverride()) return;
    instance.setStyle(buildStyle(readMapStylePref(), i18n.language), { diff: false });
    instance.once("style.load", () => setStyleEpoch((epoch) => epoch + 1));
  }, [i18n.language]);

  useEffect(() => {
    const instance = map.current;
    if (!instance) return;
    const collection = segmentFeatures(data);
    return whenStyleReady(instance, () => {
      const source = instance.getSource(SOURCE) as maplibregl.GeoJSONSource | undefined;
      if (source) {
        source.setData(collection);
        return;
      }
      instance.addSource(SOURCE, { type: "geojson", data: collection });
      instance.addLayer({
        id: LAYER,
        type: "line",
        source: SOURCE,
        layout: { "line-cap": "round" },
        paint: linePaint(),
      });
    });
  }, [data, styleEpoch]);

  // Colour tokens resolve when the paint is written, so only a theme change
  // re-writes it.
  useEffect(() => {
    const instance = map.current;
    if (!instance) return;
    return whenStyleReady(instance, () => {
      if (instance.getLayer(LAYER)) repaintLayer(instance, LAYER, linePaint());
    });
  }, [theme]);

  const boundsKey = (segmentBounds(segments) ?? fallbackBounds)?.join(",") ?? "";
  useEffect(() => {
    const instance = map.current;
    if (!instance || !boundsKey) return;
    const [west, south, east, north] = boundsKey.split(",").map(Number);
    return whenStyleReady(instance, () => {
      instance.fitBounds(
        [
          [west, south],
          [east, north],
        ],
        { padding: 30, maxZoom: 15, duration: 0 },
      );
    });
  }, [boundsKey]);

  return (
    <>
      <Legend />
      <div ref={container} style={{ height: failed ? 0 : 480, borderRadius: 6 }} />
      {failed && <p style={MUTED}>{t("slow_zones.map_unavailable")}</p>}
    </>
  );
}

function SlowZoneTable({
  zones,
  weeks,
  onSelect,
}: {
  zones: SlowZoneSegmentData[];
  weeks: string[];
  onSelect: (key: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <table style={SHARED_TABLE}>
      <thead>
        <tr>
          <th style={th()}>{t("slow_zones.col.segment")}</th>
          <th style={th()}>{t("slow_zones.col.routes")}</th>
          <th style={th()}>{t("slow_zones.col.since")}</th>
          <th style={th({ align: "right" })}>{t("slow_zones.col.excess")}</th>
          <th style={th({ align: "right" })}>{t("slow_zones.col.speed")}</th>
          <th style={th({ align: "right" })}>{t("slow_zones.col.trips")}</th>
          <th style={th({ align: "right" })}>{t("slow_zones.col.minutes_lost")}</th>
          <th style={th()}>{t("slow_zones.col.weeks")}</th>
        </tr>
      </thead>
      <tbody>
        {zones.map((s) => (
          <tr key={segmentKey(s)}>
            <td style={td()}>
              <button type="button" style={LINK_BUTTON} onClick={() => onSelect(segmentKey(s))}>
                {stopPair(s)}
              </button>
            </td>
            <td style={td()}>{s.routes.join(", ")}</td>
            <td style={td()}>
              {s.slow_since == null
                ? EM_DASH
                : t(streakFillsWindow(s, weeks) ? "slow_zones.since_at_least" : "slow_zones.since", {
                    date: formatDate(s.slow_since),
                    weeks: s.slow_weeks,
                  })}
            </td>
            <td style={td({ align: "right" })}>{seconds(s.latest?.excess_sec)}</td>
            <td style={td({ align: "right" })}>{oneDecimal(s.latest?.speed_kmh)}</td>
            <td style={td({ align: "right" })}>{oneDecimal(s.latest?.trips_per_day)}</td>
            <td style={td({ align: "right" })}>{oneDecimal(s.latest?.minutes_lost_per_day)}</td>
            <td style={td()}>
              <InlineSparkline points={observedExcess(s)} width={80} height={20} drawOn={false} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SegmentDetail({ segment }: { segment: SlowZoneSegmentData }) {
  const { t } = useTranslation();
  const latest: SegmentWeek | null = segment.latest;
  return (
    <p style={{ fontSize: "var(--text-sm)" }}>
      {latest == null
        ? t("slow_zones.detail_unobserved", { pair: stopPair(segment) })
        : t("slow_zones.detail", {
            pair: stopPair(segment),
            routes: segment.routes.join(", "),
            p50: seconds(latest.run_p50_sec),
            p85: seconds(latest.run_p85_sec),
            scheduled: seconds(latest.scheduled_run_sec),
            excess: seconds(latest.excess_sec),
            speed: oneDecimal(latest.speed_kmh),
            distance: segment.distance_m == null ? EM_DASH : formatNumber(segment.distance_m),
            samples: latest.samples,
          })}
    </p>
  );
}

function Legend() {
  const { t } = useTranslation();
  return (
    <DelayScaleLegend title={t("slow_zones.legend.title")}>
      <span className="delay-scale-legend__item">
        <i
          aria-hidden="true"
          style={{ width: 18, height: FEW_WIDTH, background: "var(--text-tertiary)", opacity: FEW_OPACITY }}
        />
        {t("slow_zones.legend.few")}
      </span>
      <span className="delay-scale-legend__item">
        <i aria-hidden="true" style={{ width: 18, height: SLOW_ZONE_WIDTH, background: "var(--text-tertiary)" }} />
        {t("slow_zones.legend.slow_zone")}
      </span>
    </DelayScaleLegend>
  );
}
