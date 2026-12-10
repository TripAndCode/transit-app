import type { CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { useScopedAnnotations } from "../api/annotations";
import { annotationHover } from "./charts/chartAnnotations";

const SECTION: CSSProperties = { display: "flex", flexDirection: "column", gap: 8, marginTop: 20 };
const MUTED: CSSProperties = { color: "var(--text-secondary)", fontSize: "var(--text-sm)", margin: 0 };
const LIST: CSSProperties = { margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 4 };

/** The period's annotations at a place or along a corridor: the context that
 *  qualifies the observed figures above it. Operator and route names are added
 *  where a mark belongs to some of the operators read, or names routes. */
export function ScopedAnnotations({
  kind,
  id,
  from,
  to,
}: {
  kind: "place" | "corridor";
  id: string | number;
  from: string;
  to: string;
}) {
  const { t } = useTranslation();
  const query = useScopedAnnotations(kind, id, from, to);
  const data = query.data;
  const sep = t("common.list_separator");
  const names = new Map(data?.agencies.map((a) => [a.agency_id, a.name]));
  const failed = new Map<number, string[]>();
  for (const f of data?.failed ?? []) {
    failed.set(f.agency_id, [...(failed.get(f.agency_id) ?? []), t(`annotations.kind.${f.kind}`)]);
  }
  const headingId = `${kind}-annotations`;
  return (
    <section aria-labelledby={headingId} style={SECTION} data-testid="scoped-annotations">
      <h2 id={headingId}>{t("annotations.scoped.title")}</h2>
      {query.error && !data ? (
        <p style={MUTED}>{t("annotations.scoped.unavailable")}</p>
      ) : !data ? null : (
        <>
          <p style={MUTED}>{t("annotations.scoped.basis")}</p>
          {data.annotations.length === 0 ? (
            <p style={MUTED}>{t("annotations.scoped.empty")}</p>
          ) : (
            <ul style={LIST}>
              {data.annotations.map((a, i) => {
                const subset = a.agency_ids.length > 0 && a.agency_ids.length < data.agencies.length;
                return (
                  <li key={i}>
                    {annotationHover(a, t)}
                    {subset && (
                      <span style={MUTED}>
                        {" "}
                        {t("annotations.scoped.operators", {
                          names: a.agency_ids.map((x) => names.get(x) ?? String(x)).join(sep),
                        })}
                      </span>
                    )}
                    {a.routes.length > 0 && (
                      <span style={MUTED}> {t("annotations.scoped.routes", { codes: a.routes.join(sep) })}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {failed.size > 0 && (
            <p style={MUTED} data-testid="scoped-annotations-failed">
              {t("annotations.scoped.partly_unavailable", {
                items: [...failed]
                  .map(([agencyId, kinds]) =>
                    t("annotations.scoped.failed_item", {
                      operator: names.get(agencyId) ?? String(agencyId),
                      kinds: kinds.join(sep),
                    }),
                  )
                  .join(sep),
              })}
            </p>
          )}
        </>
      )}
    </section>
  );
}
