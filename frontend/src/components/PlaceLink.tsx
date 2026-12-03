import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { placeHref, usePlaceOfStop } from "../pages/places/placesApi";

/** A link from one operator's stop to its place, where every operator
 *  serving it is read side by side; nothing while the place is unknown. */
export function PlaceLink({ agencyId, stopId }: { agencyId: number; stopId: string }) {
  const { t } = useTranslation();
  const { data } = usePlaceOfStop(agencyId, stopId);
  if (!data) return null;
  return (
    <Link to={placeHref(data.place_id)} style={{ fontSize: "var(--text-sm)" }}>
      {t("places.open_place")}
    </Link>
  );
}
