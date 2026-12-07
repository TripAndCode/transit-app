import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { useRouteNames } from "../../api/useRouteNames";
import { destHref } from "../../routes/destinations";
import { DefinitionMetaBlock } from "../DefinitionMetaBlock";
import { EmptyState } from "../EmptyState";
import { SHARED_TABLE } from "../tableStyles";
import { CardLeadHeaders, CardRow } from "./CardRow";
import type { CouncilPeriod } from "./CouncilReportCards";
import { ReportCardError } from "./ReportCardError";
import { IssueStatus } from "./RouteReportCard";
import { useCouncilReportCards, type CouncilReportCardsResponse } from "./reportCardApi";
import { formatMonth } from "./reportCardModel";
import "./reportCard.css";

type Issued = Extract<CouncilReportCardsResponse, { state: "issued" }>;

/** Each route's grade for the issued month the council report's period
 *  reaches, read as issued and never computed. A screen-only section: it is
 *  hidden in print and stays out of the report's snapshots and files. */
export function CouncilReportCardsTable({ agencyId, from, to, routes }: CouncilPeriod) {
  const { t } = useTranslation();
  const { search } = useLocation();
  const query = useCouncilReportCards(agencyId, from, to);
  const data = query.data;
  return (
    <section className="report-card print-hide" aria-labelledby="council-report-cards-title">
      <div className="report-card__head">
        <h3 id="council-report-cards-title">
          {data?.state === "issued"
            ? t("report_card.council.title_month", { month: formatMonth(data.month) })
            : t("report_card.council.title")}
        </h3>
      </div>
      <p className="report-card__muted">{t("report_card.council.admin_only")}</p>
      {query.error && <ReportCardError error={query.error} onRetry={() => void query.refetch()} />}
      {data?.state === "no_closed_month" && <p>{t("report_card.council.no_closed_month")}</p>}
      {data?.state === "not_issued" && (
        <>
          <p>{t("report_card.council.not_issued", { month: formatMonth(data.month) })}</p>
          <p>
            <Link to={destHref(agencyId, "routes", withoutReport(search), { by: "report_cards", card_month: data.month })}>
              {t("report_card.council.open_list", {
                month: formatMonth(data.month),
                screen: t("nav.routes"),
                view: t("report_card.mode_cards"),
              })}
            </Link>
          </p>
        </>
      )}
      {data?.state === "issued" && <IssuedCards data={data} agencyId={agencyId} routes={routes} search={search} />}
    </section>
  );
}

/** The Analysis screen's search without the report it picks, which means
 *  nothing on Routes; the shared scope carries over. */
function withoutReport(search: string): string {
  const params = new URLSearchParams(search);
  params.delete("report");
  return params.toString();
}

function IssuedCards({ data, agencyId, routes, search }: { data: Issued; agencyId: number; routes: readonly string[]; search: string }) {
  const { t } = useTranslation();
  const names = useRouteNames(agencyId);
  const month = formatMonth(data.month);
  const narrowed = routes.length > 0;
  const cards = narrowed ? data.cards.filter((card) => routes.includes(card.route_code)) : data.cards;
  return (
    <>
      <div className="report-card__issue">
        <p className="report-card__muted">{t("report_card.council.basis", { month })}</p>
        <IssueStatus issued={data.issued} />
        {narrowed && <p className="report-card__muted">{t("report_card.council.routes_only")}</p>}
      </div>
      {cards.length === 0 ? (
        <EmptyState
          title={narrowed ? t("report_card.council.routes_none", { month }) : t("report_card.list_empty", { month })}
        />
      ) : (
        <div style={{ width: "100%", overflowX: "auto", marginTop: 12 }}>
          <table style={SHARED_TABLE}>
            <thead>
              <tr>
                <CardLeadHeaders />
              </tr>
            </thead>
            <tbody>
              {cards.map((card) => (
                <CardRow key={card.route_code} agencyId={agencyId} month={data.month} card={card} names={names} search={search} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <DefinitionMetaBlock definition={data.definition} />
    </>
  );
}
