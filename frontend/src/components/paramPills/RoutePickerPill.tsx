/**
 * RoutePickerPill — searchable route selector.
 *
 * A field-like trigger (search glyph + selected route name, or a search-prompt
 * placeholder when unset) opens a popover: a live-search input filtering
 * routes by code / short name / long name, then a list where each option shows the
 * route's compact label with where it runs as a muted sub-label. When `delays` is supplied
 * (a per-route avg delay map), each row also shows a warm-ramp delay chip. Results
 * are capped at 50. Closes on outside click, Escape, or selection.
 *
 * Opens downward by default, but flips upward when there isn't enough room
 * below the trigger (e.g. this component also renders inside QuestionDock,
 * which is docked at the bottom of the viewport) — otherwise the popover
 * renders mostly or entirely off-screen with no way to scroll to it.
 */
import { useState, useRef, useLayoutEffect } from "react";
import { useTranslation } from "react-i18next";
import { useRoutes } from "../../api/hooks";
import type { Route } from "../../api/types";
import { routesAlike } from "../../api/routeDisplayName";
import { routeWhereText, useRouteNames } from "../../api/useRouteNames";
import { RoutePartsLabel } from "../RouteLabel";
import { delayRampVar } from "../../styles/tokens";
import { usePopoverDismiss } from "../../hooks/usePopoverDismiss";
import "./RoutePickerPill.css";
import { fixedTenth } from "../../utils/format";
import { searchKey } from "../../utils/searchText";

/** Popover's own rendered height (search input + max-height list + padding/border),
 *  matching RoutePickerPill.css's .rp-list max-height (280px) plus chrome. Used to
 *  decide whether there's enough room below the trigger to open downward. */
const POPOVER_HEIGHT_ESTIMATE = 340;

const SearchIcon = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
    <circle cx="11" cy="11" r="7" />
    <line x1="21" y1="21" x2="16.5" y2="16.5" />
  </svg>
);

/** Props for {@link RoutePickerPill}. */
type RoutePickerPillProps = {
  label: string;
  value: string | null;
  agencyId: number;
  placeholder: string;
  onChange: (next: string) => void;
  disabled?: boolean;
  /** Optional per-route avg delay (minutes), keyed by route_code; shows a warm-ramp chip. */
  delays?: Record<string, number | null | undefined>;
  /** When non-empty, only these route codes are offered. */
  limitTo?: readonly string[];
};

/** Searchable route picker that filters routes by code/name and emits the selected route code. */
export function RoutePickerPill({
  label,
  value,
  agencyId,
  placeholder,
  onChange,
  disabled,
  delays,
  limitTo,
}: RoutePickerPillProps) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [openUp, setOpenUp] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const { t } = useTranslation();
  const { data: allRoutes = [], isLoading } = useRoutes(agencyId);
  const routes = limitTo?.length ? scopeRouteRows(allRoutes, limitTo, isLoading) : allRoutes;
  const names = useRouteNames(agencyId);

  function close(refocus = true) {
    setQ("");
    setOpen(false);
    if (refocus) triggerRef.current?.focus();
  }

  // Decide open direction once, right when the popover mounts — measuring the
  // trigger's position against the viewport before paint avoids a visible flip.
  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const spaceBelow = window.innerHeight - rect.bottom;
    const spaceAbove = rect.top;
    setOpenUp(spaceBelow < POPOVER_HEIGHT_ESTIMATE && spaceAbove > spaceBelow);
  }, [open]);

  usePopoverDismiss(open, ref, (reason) => close(reason === "escape"));

  const ql = searchKey(q);
  const filteredList = (ql
    ? routes.filter(
        (r) =>
          searchKey(r.route_code ?? "").includes(ql) ||
          searchKey(r.route_long_name ?? "").includes(ql) ||
          searchKey(r.route_short_name ?? "").includes(ql),
      )
    : routes
  ).filter((r) => r.route_code != null);
  const filtered = filteredList.slice(0, 50);
  // Read across every route, not just the matches, so a row's text holds
  // still while the search narrows the list.
  const alike = routesAlike(routes.flatMap((r) => (r.route_code ? [{ key: r.route_code, full: names.describe(r.route_code) }] : [])));

  const display = value ? names.format(value) : placeholder;

  return (
    <div ref={ref} className="rp">
      <button
        ref={triggerRef}
        type="button"
        className={`rp-trigger${value ? "" : " is-empty"}${open ? " is-open" : ""}`}
        onClick={() => !disabled && setOpen((v) => !v)}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={value ? t("common.label_value", { label, value: display }) : label}
      >
        <span className="rp-glyph" aria-hidden>
          <SearchIcon />
        </span>
        <span className="rp-value">{display}</span>
        <span className="rp-caret" aria-hidden>
          ▾
        </span>
      </button>
      {open && (
        <div role="listbox" className={`rp-pop${openUp ? " rp-pop-up" : ""}`}>
          <div className="rp-search-wrap">
            <span className="rp-search-icon" aria-hidden>
              <SearchIcon />
            </span>
            <input
              type="text"
              className="rp-search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={placeholder}
              // eslint-disable-next-line jsx-a11y/no-autofocus -- search field of a just-opened route picker dropdown; focusing it is the expected UX
              autoFocus
            />
          </div>
          <div className="rp-list">
            {isLoading && <div className="rp-msg">…</div>}
            {!isLoading && filtered.length === 0 && <div className="rp-msg">—</div>}
            {filtered.map((r) => {
              const code = r.route_code;
              const parts = code != null ? names.parts.get(code) : undefined;
              // Where the route runs has its own column, with the route_id
              // added only where nothing else tells two routes apart.
              const where = parts
                ? [routeWhereText(parts, t), code != null && alike.has(code) ? `(${parts.id})` : null].filter(Boolean).join(" ") || null
                : null;
              const delay = code != null ? delays?.[code] : null;
              return (
                <button
                  key={code ?? `_null_${r.route_id}`}
                  type="button"
                  role="option"
                  className="rp-opt"
                  aria-selected={code === value}
                  onClick={() => {
                    if (code != null) onChange(code);
                    close();
                  }}
                >
                  <span className="rp-opt-name">
                    {parts ? <RoutePartsLabel parts={parts} compact nameOnly /> : names.format(code)}
                  </span>
                  {where ? <span className="rp-opt-where clamp-2">{where}</span> : <span />}
                  {delay != null ? (
                    <span className="rp-opt-delay">
                      <span className="rp-delay-dot" style={{ background: delayRampVar(delay) }} />
                      <span className="rp-delay-val">{fixedTenth(delay)}</span>
                    </span>
                  ) : (
                    <span />
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

/** The rows for a scope's routes. A scope route the timetable no longer lists
 *  still has observations the analyses can read, so it is offered by its code
 *  rather than dropped. */
function scopeRouteRows(all: readonly Route[], codes: readonly string[], isLoading: boolean): Route[] {
  const listed = all.filter((r) => r.route_code != null && codes.includes(r.route_code));
  if (isLoading) return listed;
  const unlisted = codes
    .filter((c) => !all.some((r) => r.route_code === c))
    .map((c) => ({ route_id: c, route_code: c, route_short_name: null, route_long_name: null, trip_headsigns: [] }));
  return [...listed, ...unlisted];
}
