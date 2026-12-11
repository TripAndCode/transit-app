import { useTranslation } from "react-i18next";
import "./TablePager.css";

/** Turns a ranked table's pages, or lays every row out at once. Ranks run on
 *  across pages, so the second page opens at rank `pageSize + 1`. */
export function TablePager({
  page,
  pageSize,
  count,
  showAll,
  onPage,
  onShowAll,
}: {
  page: number;
  pageSize: number;
  count: number;
  showAll: boolean;
  onPage: (page: number) => void;
  onShowAll: (on: boolean) => void;
}) {
  const { t } = useTranslation();
  const lastPage = Math.max(0, Math.ceil(count / pageSize) - 1);
  const from = page * pageSize + 1;
  const to = Math.min(count, from + pageSize - 1);
  return (
    <nav className="table-pager" aria-label={t("routeTable.pager.label")}>
      <span className="table-pager__range" aria-live="polite">
        {showAll ? t("routeTable.pager.all", { total: count }) : t("routeTable.pager.range", { from, to, total: count })}
      </span>
      {!showAll && page > 0 && (
        <button type="button" className="btn btn--secondary btn--sm" onClick={() => onPage(page - 1)}>
          {t("routeTable.pager.prev", { count: pageSize })}
        </button>
      )}
      {!showAll && page < lastPage && (
        <button type="button" className="btn btn--secondary btn--sm" onClick={() => onPage(page + 1)}>
          {t("routeTable.pager.next", { count: Math.min(pageSize, count - to) })}
        </button>
      )}
      <button type="button" className="btn btn--ghost btn--sm" onClick={() => onShowAll(!showAll)}>
        {showAll ? t("routeTable.pager.paged", { count: pageSize }) : t("routeTable.pager.show_all", { count })}
      </button>
    </nav>
  );
}
