import {
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { useLocation, useMatch, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { MapPin, Search } from "lucide-react";
import { useAgencies, useRoutes } from "../api/hooks";
import { useRouteNames } from "../api/useRouteNames";
import { explicitScopeQuery, useScope, type TimeBand } from "../api/scope";
import { useScreenQuery, withQuery } from "../api/screenScope";
import { buildTimeBandOptions } from "./timeBandOptions";
import { REPORT_TYPE_IDS, buildReportTypeLabels } from "../tabs/reportTypes";
import { useTheme } from "../styles/useTheme";
import { filterItems, type Searchable } from "./commandPaletteMatch";
import { routeRowFor, routeRows, type RouteRow } from "./paletteRoutes";
import { isTypingTarget } from "../utils/isTypingTarget";
import { onActivateKey } from "../utils/a11y";
import { modifierKeyLabel } from "../utils/platform";
import { withStorage, writeStorage } from "../utils/safeStorage";
import { COMMAND_PALETTE_OPEN_EVENT } from "./commandPaletteEvents";
import { GO_TO_TARGETS } from "./paletteNavTargets";
import { agencySwitchHref, reportDestination, reportHref, routesHref } from "../routes/destinations";
import { OverlayBase } from "./ui/OverlayBase";
import { Z_INDEX } from "../styles/zIndex";
import "./commandPalette.css";

const RECENTS_KEY = "transit.commandPaletteRecents";
const MAX_RECENTS = 8;
const GO_CHORD_TIMEOUT_MS = 900;

type PaletteGroup = "recent" | "nav" | "agency" | "route" | "report" | "timeband" | "action";

const GROUP_ORDER: readonly PaletteGroup[] = ["recent", "nav", "agency", "route", "report", "timeband", "action"];

type PaletteItem = Searchable & {
  id: string;
  group: PaletteGroup;
  badge?: string;
  keys?: string[];
  run: () => void;
};

function readRecentIds(): string[] {
  return withStorage(
    "localStorage",
    (storage) => {
      const raw = storage.getItem(RECENTS_KEY);
      if (!raw) return [];
      const parsed: unknown = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
    },
    [],
  );
}

/** Where storage refuses the write, recents just don't persist. */
function writeRecentIds(ids: string[]): void {
  writeStorage("localStorage", RECENTS_KEY, JSON.stringify(ids.slice(0, MAX_RECENTS)));
}

function pushRecentId(id: string): string[] {
  const next = [id, ...readRecentIds().filter((existing) => existing !== id)].slice(0, MAX_RECENTS);
  writeRecentIds(next);
  return next;
}

function buildAgencyItems(
  agencies: { agency_id: number; agency_name: string }[] | undefined,
  goToAgency: (id: number) => void,
): PaletteItem[] {
  if (!agencies) return [];
  return agencies.map((a) => ({
    id: `agency:${a.agency_id}`,
    group: "agency",
    label: a.agency_name,
    run: () => goToAgency(a.agency_id),
  }));
}

/** A single variant keeps the `route:<code>` id that older recents hold. */
function routeRowId(codes: string[]): string {
  return codes.length === 1 ? `route:${codes[0]}` : `routes:${codes.join(",")}`;
}

function routeRowCodes(id: string): string[] | null {
  if (id.startsWith("route:")) return [id.slice("route:".length)];
  if (id.startsWith("routes:")) return id.slice("routes:".length).split(",").filter(Boolean);
  return null;
}

function routeRowItem(row: RouteRow, goToRoutes: (codes: string[]) => void): PaletteItem {
  return {
    id: routeRowId(row.codes),
    group: "route",
    label: row.label,
    sublabel: row.sublabel,
    badge: row.badge,
    run: () => goToRoutes(row.codes),
  };
}

function buildReportItems(t: TFunction, agencyId: number | null, goToReport: (id: string) => void): PaletteItem[] {
  if (agencyId == null) return [];
  const labels = buildReportTypeLabels(t);
  return REPORT_TYPE_IDS.map((id) => {
    const dest = reportDestination(id);
    return {
      id: `report:${id}`,
      group: "report",
      label: labels[id],
      sublabel: dest ? t(`nav.${dest}`) : undefined,
      run: () => goToReport(id),
    };
  });
}

type PaletteSection = { group: PaletteGroup; entries: { item: PaletteItem; index: number }[] };

/** One section per group, in {@link GROUP_ORDER}, items keeping their order
 *  within a group. `index` counts across sections: it is the option's id
 *  suffix, which arrow keys and `aria-activedescendant` track. */
function intoSections(items: PaletteItem[]): PaletteSection[] {
  let index = 0;
  return GROUP_ORDER.flatMap((group) => {
    const entries = items.filter((item) => item.group === group).map((item) => ({ item, index: index++ }));
    return entries.length > 0 ? [{ group, entries }] : [];
  });
}

function buildTimeBandItems(t: TFunction, agencyId: number | null, goToTimeBand: (band: TimeBand) => void): PaletteItem[] {
  if (agencyId == null) return [];
  return buildTimeBandOptions(t)
    .filter((opt) => opt.value !== "all")
    .map((opt) => ({
      id: `timeband:${opt.value}`,
      group: "timeband",
      label: opt.label,
      run: () => goToTimeBand(opt.value),
    }));
}

export function CommandPalette() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const agencyMatch = useMatch("/agencies/:agencyId/*");
  const agencyParam = agencyMatch?.params.agencyId;
  const tabRest = agencyMatch?.params["*"];
  const agencyId = agencyParam ? Number(agencyParam) : null;
  const [, updateScope] = useScope();
  const [theme, setTheme] = useTheme();

  const { data: agencies } = useAgencies();
  const { data: routes } = useRoutes(agencyId);
  const routeNames = useRouteNames(agencyId);

  const [open, setOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [recentIds, setRecentIds] = useState<string[]>([]);
  const inputRef = useRef<HTMLInputElement | null>(null);

  // Destinations open with their own last filters (see api/screenScope); only
  // an agency switch, which stays on this screen, keeps the conditions the URL
  // names.
  const screenQuery = useScreenQuery();

  function openPalette() {
    setRecentIds(readRecentIds());
    setQuery("");
    setActiveIndex(0);
    setOpen(true);
  }

  function closePalette() {
    setOpen(false);
  }

  function openSheet() {
    setOpen(false);
    setSheetOpen(true);
  }

  function goToNav(to: string) {
    if (agencyId == null) return;
    navigate(withQuery(`/agencies/${agencyId}/${to}`, screenQuery(agencyId, to)));
  }

  function goToAgency(id: number) {
    navigate(agencySwitchHref(id, tabRest, location.search, explicitScopeQuery(location.search)));
  }

  function goToRoutes(codes: string[]) {
    if (agencyId == null) return;
    const params = new URLSearchParams(screenQuery(agencyId, "routes"));
    params.set("routes", codes.join(","));
    navigate(routesHref(agencyId, params.toString()));
  }

  function goToReport(reportType: string) {
    if (agencyId == null) return;
    const dest = reportDestination(reportType);
    navigate(reportHref(agencyId, reportType, dest ? screenQuery(agencyId, dest) : ""));
  }

  function goToTimeBand(band: TimeBand) {
    // Patch the URL rather than rebuild it from the scope, so the screen's
    // own params survive; an hour filter has to go because it outranks the band.
    updateScope({ time_band: band, hour: null });
  }

  function cycleTheme() {
    setTheme(theme === "system" ? "light" : theme === "light" ? "dark" : "system");
  }

  const navItems: PaletteItem[] = GO_TO_TARGETS.map((target) => ({
    id: `nav:${target.to}`,
    group: "nav",
    label: t(target.labelKey),
    sublabel: target.sublabelKey ? t(target.sublabelKey) : undefined,
    keywords: target.keywords,
    keys: ["g", target.chordKey],
    run: () => goToNav(target.to),
  }));

  const agencyItems = buildAgencyItems(agencies, goToAgency);
  const reportItems = buildReportItems(t, agencyId, goToReport);
  const timeBandItems = buildTimeBandItems(t, agencyId, goToTimeBand);
  const actionItems: PaletteItem[] = [
    {
      id: "action:theme",
      group: "action",
      label: t("palette.action.toggle_theme"),
      sublabel: t("palette.action.toggle_theme_sublabel"),
      run: cycleTheme,
    },
    {
      id: "action:shortcuts",
      group: "action",
      label: t("palette.action.shortcuts"),
      keys: ["?"],
      run: openSheet,
    },
  ];

  const namedItems = [
    ...(agencyId != null ? navItems : []),
    ...agencyItems,
    ...reportItems,
    ...timeBandItems,
    ...actionItems,
  ];
  const itemsById = new Map(namedItems.map((item) => [item.id, item]));

  function recentItem(id: string): PaletteItem | null {
    const codes = routeRowCodes(id);
    if (!codes) return itemsById.get(id) ?? null;
    const row = routeRowFor(codes, routes ?? [], routeNames, t);
    return row && routeRowItem(row, goToRoutes);
  }

  const trimmedQuery = query.trim();
  // Recents show only before a name is typed; a typed query finds an item in
  // its own group instead. A recent whose routes partly left the feed resolves
  // to the ones still there, so two ids can land on one row.
  const recentItems: PaletteItem[] = [];
  if (!trimmedQuery) {
    for (const id of recentIds) {
      const item = recentItem(id);
      if (item && !recentItems.some((seen) => seen.id === item.id)) recentItems.push({ ...item, group: "recent" });
    }
  }
  const recentIdSet = new Set(recentItems.map((item) => item.id));
  // Before a name is typed the list holds only what is short enough to scan:
  // the screens and actions, or the agencies while none is open.
  const browseItems = [...(agencyId != null ? navItems : agencyItems), ...actionItems];
  const matchedItems = trimmedQuery
    ? [...filterItems(namedItems, query), ...routeRows(routes ?? [], routeNames, query, t).map((row) => routeRowItem(row, goToRoutes))]
    : browseItems.filter((item) => !recentIdSet.has(item.id));
  const visibleItems = intoSections([...recentItems, ...matchedItems]).flatMap((section) => section.entries.map((entry) => entry.item));
  const stopQuery = trimmedQuery && visibleItems.length === 0 ? trimmedQuery : null;
  const optionCount = visibleItems.length + (stopQuery ? 1 : 0);

  function runItem(item: PaletteItem) {
    setRecentIds(pushRecentId(item.id));
    closePalette();
    item.run();
  }

  function findStop(text: string) {
    closePalette();
    navigate(`/places?q=${encodeURIComponent(text)}`);
  }

  const pendingGoRef = useRef(false);
  const pendingGoTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function clearPendingGo() {
    pendingGoRef.current = false;
    if (pendingGoTimerRef.current) clearTimeout(pendingGoTimerRef.current);
  }

  const handleGlobalKeyDown = useEffectEvent((e: KeyboardEvent) => {
    if (open || sheetOpen) return; // the open dialog owns Escape/Tab/arrows itself
    if (isTypingTarget(e.target)) return;

    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openPalette();
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) {
      clearPendingGo();
      return;
    }
    if (pendingGoRef.current) {
      clearPendingGo();
      const target = GO_TO_TARGETS.find((g) => g.chordKey === e.key.toLowerCase());
      if (target) goToNav(target.to);
      return;
    }
    if (e.key.toLowerCase() === "g") {
      pendingGoRef.current = true;
      pendingGoTimerRef.current = setTimeout(clearPendingGo, GO_CHORD_TIMEOUT_MS);
      return;
    }
    if (e.key === "?") {
      setOpen(false);
      setSheetOpen(true);
    }
  });

  useEffect(() => {
    document.addEventListener("keydown", handleGlobalKeyDown);
    return () => {
      document.removeEventListener("keydown", handleGlobalKeyDown);
      clearPendingGo();
    };
  }, []);

  useEffect(() => {
    function onOpenEvent() {
      openPalette();
    }
    window.addEventListener(COMMAND_PALETTE_OPEN_EVENT, onOpenEvent);
    return () => window.removeEventListener(COMMAND_PALETTE_OPEN_EVENT, onOpenEvent);
  }, []);

  function onInputKeyDown(e: ReactKeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => Math.min(optionCount - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const item = visibleItems[activeIndex];
      if (item) runItem(item);
      else if (stopQuery) findStop(stopQuery);
    }
  }

  return (
    <>
      <OverlayBase
        open={open}
        onClose={closePalette}
        ariaLabel={t("palette.aria_label")}
        className="cmdp-palette"
        scrimClassName="cmdp-overlay"
        scrimZIndex={Z_INDEX.commandPalette}
        initialFocusRef={inputRef}
      >
          <div className="cmdp-input-row">
            <Search size={16} strokeWidth={1.75} aria-hidden="true" className="cmdp-input-icon" />
            <input
              ref={inputRef}
              type="text"
              className="cmdp-input"
              value={query}
              placeholder={t("palette.placeholder")}
              autoComplete="off"
              role="combobox"
              aria-expanded="true"
              aria-autocomplete="list"
              aria-controls="cmdp-listbox"
              aria-activedescendant={optionCount > 0 ? `cmdp-option-${activeIndex}` : undefined}
              onChange={(e) => {
                setQuery(e.target.value);
                setActiveIndex(0);
              }}
              onKeyDown={onInputKeyDown}
            />
            <span className="cmdp-count" aria-live="polite">
              {trimmedQuery ? t("palette.count", { count: visibleItems.length }) : null}
            </span>
          </div>
          {stopQuery && (
            <div className="cmdp-empty">
              <p className="cmdp-empty-title">{t("palette.no_results")}</p>
              <p className="cmdp-explainer">{t(agencyId != null ? "palette.zero_explainer" : "palette.zero_explainer_no_agency")}</p>
            </div>
          )}
          <div id="cmdp-listbox" className="cmdp-list" role="listbox">
            {intoSections(visibleItems).map((section) => (
              <div key={section.group} role="group" aria-label={t(`palette.group.${section.group}`)}>
                <div className="cmdp-group-label" aria-hidden="true">
                  {t(`palette.group.${section.group}`)}
                </div>
                {section.entries.map(({ item, index }) => (
                  <div
                    key={item.id}
                    id={`cmdp-option-${index}`}
                    role="option"
                    aria-selected={index === activeIndex}
                    className="cmdp-item"
                    // Not in the Tab sequence (tabIndex={-1} + the overlay's
                    // focus trap excludes it): the input owns keyboard focus
                    // and arrow-key selection, matching the ARIA combobox
                    // pattern. This is still a real activation target for a
                    // screen reader user who navigates onto it directly.
                    tabIndex={-1}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => runItem(item)}
                    onKeyDown={onActivateKey(() => runItem(item))}
                  >
                    <span className="cmdp-item-text">
                      <span className="cmdp-item-label">{item.label}</span>
                      {item.sublabel && <span className="cmdp-item-sublabel">{item.sublabel}</span>}
                    </span>
                    {item.badge && <span className="cmdp-item-badge">{item.badge}</span>}
                    {item.keys && (
                      <span className="cmdp-item-keys">
                        {item.keys.map((k, i) => (
                          <kbd key={i} className="cmdp-kbd">
                            {k}
                          </kbd>
                        ))}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            ))}
            {stopQuery && (
              <div
                id={`cmdp-option-${visibleItems.length}`}
                role="option"
                aria-selected={activeIndex === visibleItems.length}
                className="cmdp-item cmdp-find-stop"
                tabIndex={-1}
                onMouseEnter={() => setActiveIndex(visibleItems.length)}
                onClick={() => findStop(stopQuery)}
                onKeyDown={onActivateKey(() => findStop(stopQuery))}
              >
                <MapPin size={16} strokeWidth={1.75} aria-hidden="true" />
                <span className="cmdp-item-label">{t("palette.find_stop")}</span>
              </div>
            )}
          </div>
          {!trimmedQuery && agencyId != null && <p className="cmdp-hint">{t("palette.browse_hint")}</p>}
          <div className="cmdp-footer">
            <span>
              <kbd className="cmdp-kbd">↑↓</kbd> {t("palette.footer.navigate")}
            </span>
            <span>
              <kbd className="cmdp-kbd">↵</kbd> {stopQuery ? t("palette.find_stop") : t("palette.footer.select")}
            </span>
            <span>
              <kbd className="cmdp-kbd">esc</kbd> {t("common.close")}
            </span>
            {agencyId != null && <span className="cmdp-footer-hint">{t("palette.footer.go_chord")}</span>}
          </div>
      </OverlayBase>
      <OverlayBase
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        ariaLabel={t("palette.shortcuts.title")}
        className="cmdp-sheet"
        scrimClassName="cmdp-overlay"
        scrimZIndex={Z_INDEX.commandPalette}
      >
          <div className="cmdp-sheet-header">
            <h2 className="cmdp-sheet-title">{t("palette.shortcuts.title")}</h2>
            <button type="button" className="cmdp-sheet-close" onClick={() => setSheetOpen(false)} aria-label={t("common.close")}>
              ×
            </button>
          </div>
          <ul className="cmdp-sheet-list">
            <li>
              <span>{t("palette.shortcuts.open_palette")}</span>
              <span className="cmdp-item-keys">
                <kbd className="cmdp-kbd">{modifierKeyLabel()}</kbd>
                <kbd className="cmdp-kbd">K</kbd>
              </span>
            </li>
            {GO_TO_TARGETS.map((target) => (
              <li key={target.to}>
                <span>{t("palette.shortcuts.go_to", { target: t(target.labelKey) })}</span>
                <span className="cmdp-item-keys">
                  <kbd className="cmdp-kbd">g</kbd>
                  <kbd className="cmdp-kbd">{target.chordKey}</kbd>
                </span>
              </li>
            ))}
            <li>
              <span>{t("palette.shortcuts.open_shortcuts")}</span>
              <span className="cmdp-item-keys">
                <kbd className="cmdp-kbd">?</kbd>
              </span>
            </li>
            <li>
              <span>{t("palette.shortcuts.extend_brush")}</span>
              <span className="cmdp-item-keys">
                <kbd className="cmdp-kbd">⇧</kbd>
                <kbd className="cmdp-kbd">←/→</kbd>
              </span>
            </li>
          </ul>
      </OverlayBase>
    </>
  );
}
