import { useTranslation } from "react-i18next";
import "./TablePager.css";

/** Turns a ranked table's pages, or lays every row out at once. Ranks run on
 *  across pages, so the second page opens at rank `pageSize + 1`. `count` is
 *  the rows it pages and `total` the routes they rank among, which is more
 *  when the table holds only the top `count`. */
export function TablePager({
  page,
  pageSize,
  count,
  total,
  showAll,
  onPage,
  onShowAll,
}: {
  page: number;
  pageSize: number;
  count: number;
  total: number;
  showAll: boolean;
  onPage: (page: number) => void;
  onShowAll: (on: boolean) => void;
}) {
  const { t } = useTranslation();
  const lastPage = Math.max(0, Math.ceil(count / pageSize) - 1);
  const from = page * pageSize + 1;
  const to = Math.min(count, from + pageSize - 1);
  const topOnly = total > count;
  const atStart = page === 0;
  const atEnd = page >= lastPage;
  const status = showAll
    ? topOnly
      ? t("routeTable.pager.top", { count })
      : t("routeTable.pager.all", { total: count })
    : t("routeTable.pager.range", { from, to, total });
  return (
    <nav className="table-pager" aria-label={t("routeTable.pager.label")}>
      <span className="table-pager__range" aria-live="polite">
        {status}
      </span>
      {/* An end's button stays mounted and only reads as unavailable: a
          `disabled` one, or one taken away, drops the keyboard focus. */}
      {!showAll && lastPage > 0 && (
        <>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            aria-disabled={atStart || undefined}
            onClick={atStart ? undefined : () => onPage(page - 1)}
          >
            {t("routeTable.pager.prev", { count: pageSize })}
          </button>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            aria-disabled={atEnd || undefined}
            onClick={atEnd ? undefined : () => onPage(page + 1)}
          >
            {t("routeTable.pager.next", { count: atEnd ? pageSize : Math.min(pageSize, count - to) })}
          </button>
        </>
      )}
      <button type="button" className="btn btn--ghost btn--sm" onClick={() => onShowAll(!showAll)}>
        {showAll
          ? t("routeTable.pager.paged", { count: pageSize })
          : t(topOnly ? "routeTable.pager.show_top" : "routeTable.pager.show_all", { count })}
      </button>
    </nav>
  );
}
