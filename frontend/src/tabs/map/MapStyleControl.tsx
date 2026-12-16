import { useRef, useState, type ReactNode } from "react";
import type { TFunction } from "i18next";
import type { Map as MLMap } from "maplibre-gl";
import { buildThumbnailUrl, DEFAULT_THUMBNAIL_VIEW, MAP_STYLES, MAX_DIM_AMOUNT, type MapStyleId } from "../../styles/mapStyle";
import { Tooltip } from "../../components/Tooltip";
import { useTopmostEscape } from "../../hooks/useFocusTrap";

const THUMB_PX = 44;
/** The entry sits in a row of small text buttons under the map, so its
 *  thumbnail is an icon there, not a tile. */
const ENTRY_THUMB_PX = 18;

/** An optional overlay the operator can switch on from the style panel. */
type LayerChip = { id: string; label: string; hint: string; on: boolean; onToggle: () => void; icon: ReactNode };

function Tile({
  label,
  active,
  thumbSrc,
  onClick,
}: {
  label: string;
  active: boolean;
  thumbSrc: string;
  onClick: () => void;
}) {
  return (
    <button type="button" className="ops-style-control__tile" aria-pressed={active} onClick={onClick}>
      <img
        src={thumbSrc}
        alt=""
        width={THUMB_PX}
        height={THUMB_PX}
        className={active ? "ops-style-control__thumb ops-style-control__thumb--active" : "ops-style-control__thumb"}
      />
      <span className={active ? "ops-style-control__label ops-style-control__label--active" : "ops-style-control__label"}>
        {label}
      </span>
    </button>
  );
}

export function MapStyleControl({
  value,
  onChange,
  dimAmount,
  onDimChange,
  mapRef,
  lang = "ja",
  layers = [],
  t,
}: {
  value: MapStyleId;
  onChange: (id: MapStyleId) => void;
  dimAmount: number;
  onDimChange: (amount: number) => void;
  mapRef?: React.MutableRefObject<MLMap | null>;
  /** UI language, for picking a style's English tile template (only `std` has
   *  one) — matches the same `lang.startsWith("en")` rule `buildStyle` uses. */
  lang?: string;
  /** Overlay toggles rendered as chips under the dim slider. */
  layers?: LayerChip[];
  t: TFunction;
}) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState(DEFAULT_THUMBNAIL_VIEW);
  const entryRef = useRef<HTMLButtonElement>(null);
  const current = MAP_STYLES.find((s) => s.id === value) ?? MAP_STYLES[0];

  // Reads the map's current view (an imperative MapLibre instance, not React
  // state) so a thumbnail reflects where the operator is actually looking
  // rather than a fixed reference tile. Sampled on every open/close rather
  // than in an effect afterwards: both updates batch into one commit, so the
  // tiles never render once at the previous view and immediately refetch at
  // the current one. Sampling on close too keeps the always-visible entry
  // thumbnail honest after a pan — the map stays draggable behind this
  // overlay. Not resampled while open, so the non-current style tiles are
  // only fetched when the panel is actually expanded.
  function setOpenSamplingView(next: boolean) {
    const map = mapRef?.current;
    if (map) {
      const center = map.getCenter();
      setView({ lng: center.lng, lat: center.lat, zoom: map.getZoom() });
    }
    setOpen(next);
  }

  // Escape only: the panel is non-modal over a map that stays draggable, so
  // a press on the map leaves it open.
  useTopmostEscape(open, () => {
    setOpenSamplingView(false);
    entryRef.current?.focus();
  });

  const dimPercent = Math.round(dimAmount * 100);
  const maxDimPercent = Math.round(MAX_DIM_AMOUNT * 100);

  return (
    <div className="ops-style-control">
      <button
        ref={entryRef}
        type="button"
        className="btn btn--ghost btn--sm ops-style-control__entry"
        aria-label={t("map.style.label")}
        aria-expanded={open}
        onClick={() => setOpenSamplingView(!open)}
      >
        <img
          src={buildThumbnailUrl(current.id, lang, view)}
          alt=""
          width={ENTRY_THUMB_PX}
          height={ENTRY_THUMB_PX}
          className="ops-style-control__entry-thumb"
        />
        {t("map.style.layers")}
      </button>

      {open && (
        <div className="ops-style-control__panel map-chrome">
          <div className="ops-style-control__tiles">
            {MAP_STYLES.map((s) => (
              <Tile
                key={s.id}
                label={t(s.labelKey)}
                active={s.id === value}
                thumbSrc={buildThumbnailUrl(s.id, lang, view)}
                onClick={() => {
                  onChange(s.id);
                  setOpenSamplingView(false);
                }}
              />
            ))}
          </div>
          <div className="ops-style-control__dim">
            <label htmlFor="ops-map-dim">{t("map.style.dim_label")}</label>
            <input
              id="ops-map-dim"
              type="range"
              min={0}
              max={maxDimPercent}
              step={5}
              value={dimPercent}
              onChange={(e) => onDimChange(Number(e.target.value) / 100)}
            />
            <output htmlFor="ops-map-dim" className="num">{dimPercent}%</output>
          </div>
          {layers.length > 0 && (
            <div className="ops-style-control__layers" role="group" aria-label={t("map.style.layers")}>
              {layers.map((layer) => (
                <Tooltip key={layer.id} label={layer.hint}>
                  <button type="button" className="ops-style-control__chip" aria-pressed={layer.on} onClick={layer.onToggle}>
                    <span className="ops-style-control__chip-icon" aria-hidden="true">{layer.icon}</span>
                    {layer.label}
                  </button>
                </Tooltip>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
