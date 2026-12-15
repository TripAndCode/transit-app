import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAgencies } from "../../api/hooks";
import { scopeToQueryString, useScope } from "../../api/scope";
import { destHref } from "../../routes/destinations";
import { EmptyState } from "../EmptyState";

/** A basic-data feed carries on-time performance and nothing timetable-matched,
 *  so a screen built on matched records says so once, naming the agency, and
 *  points to delay by time of day, which that feed does support. */
export function BasicFeedState({
  aid,
  titleKey,
}: {
  aid: number;
  titleKey: "reports.why.basic_title" | "slow_zones.basic_title";
}) {
  const { t } = useTranslation();
  const [ctx] = useScope();
  const navigate = useNavigate();
  const agency = useAgencies().data?.find((a) => a.agency_id === aid)?.agency_name ?? "";
  return (
    <EmptyState
      title={t(titleKey, { agency })}
      hint={t("capability.basic.reason")}
      recoveries={[
        {
          label: t("reports.dwell_run.see_when"),
          onClick: () => navigate(destHref(aid, "time", `?${scopeToQueryString(ctx)}`)),
        },
      ]}
    />
  );
}
