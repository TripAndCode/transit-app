import { use, useId, useRef, useState, type ComponentType, type FocusEvent } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { useAgencies, useScopeCoverage, useScopeSummary } from "../../api/hooks";
import {
  DataEndContext,
  ScopeRouteContext,
  defaultPeriod,
  presetScopePatch,
  scopeAfterPatch,
  useScope,
  type Scope,
  type ScopePatch,
} from "../../api/scope";
import { MOBILE_BREAKPOINT_QUERY, useMediaQuery } from "../../hooks/useMediaQuery";
import { useAgencyId } from "../../api/useAgencyId";
import type { ScopeCoverage, ScopeSummary } from "../../api/types";
import { useRouteNames } from "../../api/useRouteNames";
import { usePlaceLabels } from "../../api/usePlaceLabels";
import { PresetMenu } from "../PresetMenu";
import { barConditions } from "./barConditions";
import { CONTROLS } from "./controlForToken";
import { ScopePopover } from "./ScopePopover";
import type { ControlProps } from "./scopeControls";
import { EARLY_ANY } from "../../api/onTimeDefault";
import { directionLetter } from "../../utils/directionLetter";
import { serviceValueLabel, translationT, type LabelT } from "../../utils/filterValueLabels";
import { durationLabel, hoursLabel, periodHint, scopeTokens, type ConditionKey, type ScopeApplied, type ScopeToken } from "./scopePhrases";
import { useShellSlot } from "../shellSlot";
import "./scope.css";

type Condition = ScopeToken & { key: ConditionKey };

/** What Reset gives back for each condition. */
const RESET: Record<ConditionKey, ScopePatch> = {
  period: { from: null, to: null },
  days: { dow: "all" },
  service: { service: "all" },
  time: { time_band: "all", hour: null },
  routes: { routes: null },
  stop: { stop: null },
  dir: { dir: null },
  tolerance: { late: null },
  early: { early: null },
};

/** The controls that draw the summary's figures; the others never fetch it. */
const DATA_KEYS: ReadonlySet<ConditionKey> = new Set(["routes", "period", "days", "service", "tolerance"]);

/** A condition's value as the bar shows it. Its label already names the
 *  condition, so the value leaves the noun out: "Days: All" rather than
 *  "Days: every day", "Timetable: Weekday" rather than "Weekday timetable". */
function barValue(tok: Condition, scope: Scope, t: LabelT): string {
  switch (tok.key) {
    case "routes":
      return scope.routes.length === 0 ? translationT(t, "scope.bar.all") : tok.label;
    case "days":
      return scope.dow === "all" ? translationT(t, "scope.bar.all") : tok.label;
    case "time":
      return scope.hour == null && scope.time_band === "all" ? translationT(t, "scope.bar.all_day") : tok.label;
    case "service":
      return scope.service === "all" ? translationT(t, "scope.bar.all") : serviceValueLabel(scope.service, t);
    case "dir":
      return scope.dir == null ? tok.label : directionLetter(scope.dir);
    case "early":
      if (scope.early == null) return tok.label;
      return scope.early === EARLY_ANY
        ? translationT(t, "scope.bar.early_any")
        : translationT(t, "scope.bar.early_up_to", { span: durationLabel(scope.early, t) });
    default:
      return tok.label;
  }
}

function Item({
  token,
  value,
  hint,
  note,
  changed,
  unused,
  open,
  onToggle,
  onClose,
  disabled,
  control: Control,
  scope,
  update,
  summary,
  coverage,
}: {
  token: Condition;
  value: string;
  hint: string | null;
  note: string | null;
  changed: boolean;
  unused: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  disabled: boolean;
  control: ComponentType<ControlProps>;
  scope: Scope;
  update: (patch: ScopePatch) => void;
  summary: ScopeSummary | undefined;
  coverage: ScopeCoverage | undefined;
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLButtonElement>(null);
  const itemRef = useRef<HTMLSpanElement>(null);
  const labelId = useId();
  const valueId = useId();
  // Tab walking off the popover's last control leaves it behind; close it so
  // it does not cover what focus moves on to.
  function onBlur(e: FocusEvent<HTMLSpanElement>) {
    if (!open) return;
    const next = e.relatedTarget;
    if (next instanceof Node && e.currentTarget.contains(next)) return;
    if (next == null) return;
    onClose();
  }
  // Escape already returns focus to the control through the popover's own
  // dismiss handler, and an outside click leaves it where the click landed.
  // Cancel and Apply unmount the very button that held focus, so they
  // refocus the control, unless the bar already moved focus on because the
  // condition left the row.
  function closeAndFocus() {
    onClose();
    const active = document.activeElement;
    if (active != null && active !== document.body && !itemRef.current?.contains(active)) return;
    ref.current?.focus();
  }
  const className = unused
    ? "scope-bar__control scope-bar__control--unused"
    : changed
      ? "scope-bar__control scope-bar__control--changed"
      : "scope-bar__control";
  return (
    <span ref={itemRef} className="scope-bar__item" onBlur={onBlur}>
      <span id={labelId} className="scope-bar__label">
        {t(`scope.bar.${token.key}`)}
      </span>
      <button
        ref={ref}
        type="button"
        className={className}
        aria-labelledby={`${labelId} ${valueId}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={disabled}
        onClick={onToggle}
      >
        <span id={valueId} className="scope-bar__text">
          <span className="scope-bar__value">{value}</span>
          {token.idTag && <span className="scope-id"> {token.idTag}</span>}
          {hint != null && (
            <>
              {" "}
              <span className="scope-bar__hint">{hint}</span>
            </>
          )}
          {note != null && (
            <>
              {" "}
              <span className="scope-bar__unused">{note}</span>
            </>
          )}
        </span>
      </button>
      {open && (
        <ScopePopover label={t(`scope.popover.${token.key}`)} onClose={onClose} returnFocusTo={ref}>
          {note != null && <p className="scope-popover__unused">{note}</p>}
          {/* A popover open when the bar is disabled stays on screen, its
              controls disabled with it, rather than closing on the reader
              mid-pick. */}
          <fieldset className="scope-fieldset" disabled={disabled}>
            <Control scope={scope} update={update} summary={summary} coverage={coverage} close={closeAndFocus} disabled={disabled} />
          </fieldset>
        </ScopePopover>
      )}
    </span>
  );
}

/** A condition the screen fixes itself: its value, with no control, the
 *  reason under the row naming why. */
function LockedItem({ token, value, reasonId }: { token: Condition; value: string; reasonId: string }) {
  const { t } = useTranslation();
  const labelId = useId();
  const valueId = useId();
  return (
    <span className="scope-bar__item">
      <span id={labelId} className="scope-bar__label">
        {t(`scope.bar.${token.key}`)}
      </span>
      <button
        type="button"
        className="scope-bar__control scope-bar__control--locked"
        aria-labelledby={`${labelId} ${valueId}`}
        aria-describedby={reasonId}
        aria-disabled="true"
      >
        <span id={valueId} className="scope-bar__text">
          <span className="scope-bar__value">{value}</span>
        </span>
      </button>
    </span>
  );
}

/** The scope as a row of labelled conditions, each opening its own control.
 *  A single-choice control applies each change at once; the routes control
 *  stages its picks and commits them only on Apply. A condition changed from
 *  the default is marked. A condition the screen's data does not use
 *  (`applied`) stays in the row, greyed and named as unused, while it differs
 *  from its default, and leaves it otherwise (`barConditions`). While the
 *  screen reloads, its last answer stands, so the row does not grow every
 *  condition and shrink back on each change; before its first answer every
 *  condition shows. The saved views sit at the row's end. Under the shell's
 *  strip the whole bar renders there, so every screen shows its conditions
 *  in the same place; elsewhere it renders where it is mounted.
 *
 *  The scope is the URL's unless `source` supplies another, as a notebook
 *  thread does with the conditions it keeps for itself. `actions={false}`
 *  leaves out the saved views, which hold the URL's scope. `figures={false}` keeps the controls from drawing the scope
 *  summary, one agency's daily figures over the period, and the period from
 *  counting the days the feed holds data on, on a screen that counts by
 *  neither (Live, the agencies board).
 *
 *  `screen` carries what a screen decides for itself. Its `scope` holds the
 *  values the screen reads in place of the scope's, which the bar shows;
 *  `locked` names the conditions it fixes whatever the scope holds, which
 *  open nothing, are left alone by Reset, and carry the reason shown under
 *  the row; `labels` names a condition in the screen's own words, and
 *  `controls` replaces a condition's shared control with the screen's own,
 *  for a screen that offers fewer choices than the scope holds. */
export function ScopeBar({
  applied: appliedNow,
  source,
  actions: showActions = true,
  figures = true,
  disabled = false,
  tourAnchor,
  screen: own,
}: {
  applied?: ScopeApplied;
  source?: { scope: Scope; update: (patch: ScopePatch) => void };
  actions?: boolean;
  figures?: boolean;
  disabled?: boolean;
  tourAnchor?: string;
  screen?: {
    scope?: Partial<Scope>;
    locked?: { keys: readonly ConditionKey[]; reason: string };
    labels?: Partial<Record<ConditionKey, string>>;
    controls?: Partial<Record<ConditionKey, ComponentType<ControlProps>>>;
  };
}) {
  const { t } = useTranslation();
  const [heldApplied, setHeldApplied] = useState<ScopeApplied>(undefined);
  if (appliedNow != null && JSON.stringify(appliedNow) !== JSON.stringify(heldApplied)) setHeldApplied(appliedNow);
  const applied = appliedNow ?? heldApplied;
  const id = useAgencyId();
  const urlScope = useScope();
  const [scope, update] = source ? [source.scope, source.update] : urlScope;
  const pageRoute = use(ScopeRouteContext);
  const { data: agencies } = useAgencies();
  const dataEnd = use(DataEndContext);
  const shell = useShellSlot();
  // The data's last day, which ends the default period, arrives with the
  // agencies; until then the period is not judged against a guess.
  const resetPeriod = agencies ? defaultPeriod(dataEnd) : null;
  const locked = own?.locked;
  const lockedKeys = new Set(locked?.keys);
  const layout = barConditions(scope, applied, resetPeriod, pageRoute, lockedKeys);
  // What the bar names: the scope, with the screen's own values in place of its.
  const view: Scope = { ...layout.shown, ...own?.scope };
  const reasonId = useId();
  const shows = (key: ConditionKey) => layout.conditions.some((c) => c.key === key);
  const unusedOf = (key: ConditionKey) => layout.conditions.some((c) => c.key === key && c.unused);
  // Route and stop names are for their conditions and the saved views'
  // wording; a bar with neither never asks for the agency's routes or stops.
  const names = useRouteNames(shows("routes") || showActions ? id : null);
  const place = usePlaceLabels(id, scope.stop != null && (shows("stop") || showActions));
  const [openKey, setOpenKey] = useState<ConditionKey | null>(null);
  const sectionRef = useRef<HTMLElement>(null);
  const phone = useMediaQuery(MOBILE_BREAKPOINT_QUERY);
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();
  const agencyName = agencies?.find((a) => a.agency_id === id)?.agency_name ?? "";
  const phrases = {
    t,
    agencyName,
    routeLabel: names.format,
    routeGroup: (code: string) => names.data.get(code),
    ...place,
  };
  const tokens = new Map(
    scopeTokens(view, phrases)
      .filter((tok): tok is Condition => tok.key !== "agency")
      .map((tok) => [tok.key, tok]),
  );
  // Saved-view names and statements name only a timetable that differs, so
  // `scopeTokens` leaves "all" out; the bar shows it anyway.
  if (!tokens.has("service")) tokens.set("service", { key: "service", label: translationT(t, "scope.bar.all"), field: "service" });
  for (const [key, label] of Object.entries(own?.labels ?? {}) as [ConditionKey, string][]) {
    const tok = tokens.get(key);
    if (tok) tokens.set(key, { ...tok, label });
  }
  const conditions = layout.conditions.flatMap((c) => {
    const token = tokens.get(c.key);
    return token ? [{ ...c, token }] : [];
  });
  // A condition that was cleared, or left the row, has no popover to show.
  const open = openKey != null && shows(openKey) ? openKey : null;
  // A greyed condition's figures would describe data the screen does not cut.
  const wantsSummary = figures && open != null && DATA_KEYS.has(open) && !unusedOf(open);
  const { data: summary } = useScopeSummary(id, view, wantsSummary);
  const { data: coverage } = useScopeCoverage(id, scope.from, scope.to, figures && shows("period") && !unusedOf("period"));
  const changed = layout.conditions.some((c) => c.changed);
  // The band is in use, so the time chip stays live and only the hour is marked unused.
  const hourNote = layout.unusedHour && scope.hour != null ? t("scope.bar.unused_part", { value: hoursLabel(scope.hour, t) }) : null;

  // A change that takes the open condition out of the row unmounts its
  // popover with the focus inside it, so focus moves to the bar.
  function apply(patch: ScopePatch) {
    update(patch);
    if (open == null) return;
    const next = scopeAfterPatch(scope, patch, defaultPeriod(dataEnd));
    if (!barConditions(next, applied, resetPeriod, pageRoute, lockedKeys).conditions.some((c) => c.key === open)) {
      setOpenKey(null);
      sectionRef.current?.focus();
    }
  }

  // Reset clears every condition the row names, greyed ones too, since the
  // reader sees them there; a route's own page keeps the route it is about,
  // and a locked condition keeps whatever the scope holds for other screens.
  function reset() {
    const cleared = layout.conditions.filter((c) => !c.locked && !(c.key === "routes" && layout.onPageRoute));
    update(Object.assign({}, ...cleared.map((c) => RESET[c.key])));
    setOpenKey(null);
    sectionRef.current?.focus();
  }

  // On a phone the bar folds to one line, in the bar's order, that opens the
  // controls; the timetable, the on-time window and early departures are named
  // only once they differ from the default, and a greyed condition is only counted.
  const summaryLine = conditions
    .filter((c) => !c.unused && ((c.key !== "service" && c.key !== "tolerance" && c.key !== "early") || c.changed))
    .map((c) => c.token.label)
    .join(translationT(t, "common.list_separator"));
  const summaryText = summaryLine || t("scope.label");
  const unusedCount = layout.conditions.filter((c) => c.unused).length + (layout.unusedHour ? 1 : 0);
  const unusedText = unusedCount > 0 ? t("scope.unused_count", { count: unusedCount }) : null;
  const summaryTitle = unusedText ? summaryText + translationT(t, "common.list_separator") + unusedText : summaryText;

  function toggleExpanded() {
    // A popover left open while the panel folds would reopen with it.
    if (expanded) setOpenKey(null);
    setExpanded(!expanded);
  }

  const actions = id != null && (
    <PresetMenu
      agencyId={id}
      currentRangeCtx={scope}
      phrases={phrases}
      defaultPeriod={resetPeriod}
      onSelect={(rc) => update(presetScopePatch(rc))}
      pageRoute={pageRoute}
    />
  );

  const folded = phone && !expanded;
  const body = (
    <>
      <div className="scope-row">
        {/* A div, not a <p>: each item's popover holds block content. */}
        <div className="scope-bar">
          {conditions.map((c) =>
            c.locked ? (
              <LockedItem key={c.key} token={c.token} value={own?.labels?.[c.key] ?? barValue(c.token, view, t)} reasonId={reasonId} />
            ) : (
              <Item
                key={c.key}
                token={c.token}
                value={own?.labels?.[c.key] ?? barValue(c.token, view, t)}
                hint={c.key === "period" && !c.unused ? periodHint(scope, coverage, t) : null}
                note={c.unused ? t("scope.unapplied") : c.key === "time" ? hourNote : null}
                changed={c.changed}
                unused={c.unused}
                open={open === c.key}
                onToggle={() => setOpenKey(open === c.key ? null : c.key)}
                onClose={() => setOpenKey(null)}
                disabled={disabled}
                control={own?.controls?.[c.key] ?? CONTROLS[c.key]}
                scope={view}
                update={apply}
                summary={c.unused ? undefined : summary}
                coverage={c.unused ? undefined : coverage}
              />
            ),
          )}
          {(changed || layout.unusedHour) && (
            <button type="button" className="scope-reset" aria-label={t("scope.reset")} disabled={disabled} onClick={reset}>
              {t("scope.reset_short")}
            </button>
          )}
        </div>
        {showActions && actions && <div className="scope-actions">{actions}</div>}
      </div>
      {locked && (
        <p id={reasonId} className="scope-bar__locked-reason">
          {locked.reason}
        </p>
      )}
    </>
  );

  const section = (
    <section ref={sectionRef} tabIndex={-1} aria-label={t("scope.label")} className="scope" data-tour={tourAnchor}>
      {phone ? (
        <>
          <button
            type="button"
            className="scope-summary"
            aria-expanded={expanded}
            aria-controls={panelId}
            title={summaryTitle}
            onClick={toggleExpanded}
          >
            <span className="scope-summary__text">{summaryText}</span>
            {unusedText && (
              <>
                {" "}
                <span className="scope-summary__unused">{unusedText}</span>
              </>
            )}
            <span aria-hidden="true"> {expanded ? "▴" : "▾"}</span>
          </button>
          <div id={panelId} className="scope-panel" hidden={folded}>
            {body}
          </div>
        </>
      ) : (
        body
      )}
    </section>
  );

  if (!shell?.strip) return section;
  return shell.slot ? createPortal(section, shell.slot) : null;
}
