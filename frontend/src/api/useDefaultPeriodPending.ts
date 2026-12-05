import { useSearchParams } from "react-router-dom";
import { useAgencies } from "./hooks";
import { useAgencyId } from "./useAgencyId";

/** True while an agency page's default period is still unknown: the URL names
 *  no full from/to, and the agency list that gives the latest data day is
 *  still loading. Until then the default would end on the last closed day,
 *  and anything shown or fetched for it is replaced once the data end loads. */
export function useDefaultPeriodPending(): boolean {
  const agencyId = useAgencyId();
  const { isPending } = useAgencies();
  const [params] = useSearchParams();
  return agencyId != null && isPending && !(params.has("from") && params.has("to"));
}
