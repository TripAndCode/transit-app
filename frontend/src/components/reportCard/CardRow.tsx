import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { RouteNames } from "../../api/useRouteNames";
import { routeHref } from "../../routes/destinations";
import { RouteLabel } from "../RouteLabel";
import { td, th } from "../tableStyles";
import { GradeBadge } from "./RouteReportCard";
import type { RouteCard } from "./reportCardApi";
import { notGradedText } from "./reportCardModel";

/** The columns every list of cards leads with: route, frequency class, grade. */
export function CardLeadHeaders() {
  const { t } = useTranslation();
  return (
    <>
      <th style={th({ align: "left" })}>{t("common.route")}</th>
      <th style={th({ align: "left" })}>{t("report_card.col.frequency")}</th>
      <th style={th({ align: "left" })}>{t("report_card.col.grade")}</th>
    </>
  );
}

/** One card's row: its route, opening the route's page on *month*'s card with
 *  the rest of *search* kept, its frequency class, and its letter or why it
 *  has none, then any further cells. */
export function CardRow({
  agencyId,
  month,
  card,
  names,
  search,
  children,
}: {
  agencyId: number;
  month: string;
  card: RouteCard;
  names: RouteNames;
  search: string;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  const params = new URLSearchParams(search);
  params.set("card_month", month);
  return (
    <tr style={{ borderTop: "1px solid var(--border-soft)" }}>
      <td style={td()}>
        <Link to={routeHref(agencyId, card.route_code, params.toString())}>
          <RouteLabel code={card.route_code} names={names} compact />
        </Link>
      </td>
      <td style={td()}>{t(`report_card.frequency.${card.frequency}`)}</td>
      <td style={td()}>
        <GradeBadge grade={card.grade} />
        {card.grade == null && <span className="report-card__muted"> {notGradedText(t, card)}</span>}
      </td>
      {children}
    </tr>
  );
}
