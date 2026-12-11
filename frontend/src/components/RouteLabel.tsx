import { useTranslation } from "react-i18next";
import { payloadRouteLabelParts, routeNameText, type RouteLabelParts } from "../api/routeDisplayName";
import { routeQualifierText, routeTerminalsText, routeWhereText, type RouteNames } from "../api/useRouteNames";
import { FILTER_SEPARATOR } from "../utils/format";
import "./RouteLabel.css";

/** A route's label: its short code as a plate, its line name beside it, and
 *  where it runs on a quiet second line. `compact` drops that second line, for
 *  pickers, table cells and other tight places; where it runs then moves into
 *  the tooltip. The feed's route_id means nothing to a reader, so it is kept
 *  in the tooltip and printed only as the last resort, when the route has
 *  neither a short nor a long name; the terminals tell apart the routes that
 *  share a short code.
 *
 *  `fallbackName` is a name the caller's own payload carries, read like a
 *  short name until the static routes load or when they lack the code; with
 *  neither, the label says it is an unnamed route over its ID, on one line
 *  where the label is compact or one line. A row that carries no route at all
 *  reads as a dash.
 *
 *  `oneLine` keeps the label to a single line, cut short with an ellipsis, with
 *  the whole name in the tooltip; it implies `compact`.
 *
 *  `plateColumn` is for a list that lines its routes' names up on one
 *  column whatever their plates (see RouteLabel.css); the list's grid sets
 *  the column. */
export function RouteLabel({
  code,
  names,
  fallbackName,
  compact = false,
  oneLine = false,
  plateColumn = false,
}: {
  code: string;
  names: RouteNames;
  fallbackName?: string | null;
  compact?: boolean;
  oneLine?: boolean;
  plateColumn?: boolean;
}) {
  const { t } = useTranslation();
  const parts =
    names.parts.get(code) ??
    (fallbackName ? payloadRouteLabelParts(code, fallbackName, names.agencyName) : null);
  if (parts == null) {
    if (oneLine) {
      const text = names.format(code);
      return (
        <span className="route-label route-label--one-line" title={text}>
          <span className="route-label__line">{text}</span>
        </span>
      );
    }
    // Bare text in the list's grid would land in the plate's track.
    if (plateColumn) {
      return (
        <span className="route-label route-label--full route-label--plate-column">
          <span className="route-label__line">{names.format(code)}</span>
        </span>
      );
    }
    if (compact || !code) return <>{names.format(code)}</>;
    return (
      <span className="route-label route-label--full route-label--has-ends" title={names.format(code)}>
        <span className="route-label__line clamp-2">{t("common.route_unnamed_name")}</span>{" "}
        <span className="route-label__ends clamp-2">{t("common.route_id", { id: code })}</span>
      </span>
    );
  }
  return <RoutePartsLabel parts={parts} compact={compact} oneLine={oneLine} plateColumn={plateColumn} />;
}

/** `RouteLabel` for a caller that holds the label's parts rather than a code.
 *  A compact label still says where the route runs, inline and muted, when
 *  another route shares its plate and line name; `nameOnly` leaves that out
 *  for a caller that shows where the route runs beside the label itself. */
export function RoutePartsLabel({
  parts,
  compact: compactProp = false,
  nameOnly = false,
  oneLine = false,
  plateColumn = false,
}: {
  parts: RouteLabelParts;
  compact?: boolean;
  nameOnly?: boolean;
  oneLine?: boolean;
  plateColumn?: boolean;
}) {
  const { t } = useTranslation();
  const { plate, line, terminals, qualifier, ambiguous, id } = parts;
  const compact = compactProp || oneLine;
  const where = routeWhereText(parts, t);
  const twoLines = !compact && where != null;
  const aside = compact && ambiguous && !nameOnly ? where : null;
  const title = oneLine
    ? [routeNameText(parts), where, id].filter((piece, i, all) => piece && all.indexOf(piece) === i).join(FILTER_SEPARATOR)
    : compact && where
      ? `${where}${FILTER_SEPARATOR}${id}`
      : id;
  const className = [
    "route-label",
    compact ? "route-label--compact" : "route-label--full",
    oneLine ? "route-label--one-line" : "",
    plate ? "route-label--plated" : "",
    twoLines ? "route-label--has-ends" : "",
    plateColumn ? "route-label--plate-column" : "",
  ].filter(Boolean).join(" ");
  const pieces = [
    terminals && <span key="ends">{routeTerminalsText(terminals, t)}</span>,
    terminals?.via && (
      <span key="via" className="route-label__via">
        {t("common.route_via", { via: terminals.via })}
      </span>
    ),
    qualifier && (
      <span key="qualifier" className={qualifier.via ? "route-label__via" : undefined}>
        {routeQualifierText(qualifier, t)}
      </span>
    ),
    parts.disambiguator && <span key="code">{t("common.route_code_suffix", { code: parts.disambiguator })}</span>,
  ].filter(Boolean);
  return (
    <span className={className} title={title}>
      {plate && <span className="route-label__plate">{plate}</span>}
      {plate && line && " "}
      {/* Each line wraps once and clamps there: Japanese has no spaces, so a
          one-line ellipsis would cut a name mid-word. */}
      {line && <span className={compact ? "route-label__line" : "route-label__line clamp-2"}>{line}</span>}
      {aside && <span className="route-label__aside">{`${FILTER_SEPARATOR}${aside}`}</span>}
      {twoLines && (
        <>
          {" "}
          <span className="route-label__ends clamp-2">
            {pieces.flatMap((piece, i) => (i === 0 ? [piece] : [FILTER_SEPARATOR, piece]))}
          </span>
        </>
      )}
    </span>
  );
}
