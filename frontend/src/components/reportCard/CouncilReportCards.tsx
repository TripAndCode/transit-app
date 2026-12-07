import { lazy, Suspense } from "react";
import { useIsAdmin } from "../../api/useIsAdmin";

const CouncilReportCardsTable = lazy(() =>
  import("./CouncilReportCardsTable").then((m) => ({ default: m.CouncilReportCardsTable })),
);

/** The council report's resolved period and the routes it is narrowed to. */
export type CouncilPeriod = { agencyId: number; from: string; to: string; routes: readonly string[] };

/** The council report's route grades, under its figures on the live screen.
 *  A grade waits on the publication process, so the table is an admin's
 *  only: this is the one check publishing the grades lifts. Anyone else
 *  neither loads the table nor asks the server for it. */
export function CouncilReportCards({ period }: { period: CouncilPeriod }) {
  const isAdmin = useIsAdmin();
  if (!isAdmin) return null;
  return (
    <Suspense fallback={null}>
      <CouncilReportCardsTable {...period} />
    </Suspense>
  );
}
