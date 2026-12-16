import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  cardSubmission,
  defaultsFor,
  effectiveRoute,
  needsRoute,
  type CardSubmission,
  type CardTemplate,
} from "../../components/askCardTemplates";
import { CardTemplateIcon } from "../../components/CardTemplateIcon";
import { RoutePickerPill } from "../../components/paramPills/RoutePickerPill";
import "./landing.css";

type Props = {
  templates: CardTemplate[];
  agencyId: number;
  onSubmit: (submission: CardSubmission) => void;
  routeName: (code: string) => string;
  /** True while a dispatch is in flight: every run is disabled, so a fast
   *  double-click cannot create two conversations before the first settles. */
  busy?: boolean;
  /** The scope bar's routes, which bound every route analysis. */
  scopeRoutes: readonly string[];
};

/** The notebook's starting point: the analyses that run as they are, each with
 *  its own Run button, then the route analyses behind one shared route pick. */
export function AskLandingCards({ templates, agencyId, onSubmit, routeName, busy = false, scopeRoutes }: Props) {
  const { t } = useTranslation();
  const [picked, setPicked] = useState<string | null>(null);
  const route = effectiveRoute(picked, scopeRoutes);
  const instantId = useId();
  const routeId = useId();
  const instant = templates.filter((tpl) => !needsRoute(tpl));
  const routed = templates.filter(needsRoute);

  function submit(tpl: CardTemplate, values: Record<string, unknown>) {
    if (busy) return;
    onSubmit(cardSubmission(tpl, values, t, routeName));
  }

  function runWithRoute(tpl: CardTemplate) {
    const param = tpl.params.find((p) => p.kind === "route");
    if (!route || !param) return;
    submit(tpl, { ...defaultsFor(tpl), [param.name]: route });
  }

  return (
    <div className="ask-landing-cards">
      {instant.length > 0 && (
        <section className="ask-landing-panel" aria-labelledby={instantId}>
          <h2 id={instantId}>{t("ask.landing.cards_title")}</h2>
          <ul className="ask-landing-instant">
            {instant.map((tpl) => {
              const titleId = `${instantId}-${tpl.id}`;
              return (
                <li key={tpl.id}>
                  <div className="ask-landing-instant-text">
                    <p id={titleId} className="ask-landing-instant-title">
                      <CardTemplateIcon icon={tpl.icon} /> {cardSubmission(tpl, defaultsFor(tpl), t, routeName).user_summary}
                    </p>
                    {tpl.description_key && <p className="ask-landing-instant-desc">{t(tpl.description_key)}</p>}
                  </div>
                  <button
                    type="button"
                    className="btn btn--primary btn--sm ask-landing-run"
                    aria-describedby={titleId}
                    disabled={busy}
                    onClick={() => submit(tpl, defaultsFor(tpl))}
                  >
                    {t("ask.dock.run")}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
      {routed.length > 0 && (
        <section className="ask-landing-panel" aria-labelledby={routeId}>
          <h2 id={routeId}>{t("ask.landing.route_title")}</h2>
          <p className="ask-landing-hint">
            {scopeRoutes.length === 1 && route
              ? t("ask.landing.route_hint_scoped", { count: routed.length, route: routeName(route) })
              : t("ask.landing.route_hint", { count: routed.length })}
          </p>
          <RoutePickerPill
            label={t("ask.card.param.route_label")}
            value={route}
            agencyId={agencyId}
            placeholder={t("ask.landing.route_placeholder")}
            onChange={setPicked}
            disabled={busy}
            limitTo={scopeRoutes}
          />
          <div className="ask-landing-routed">
            {routed.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={!route || busy}
                onClick={() => runWithRoute(tpl)}
              >
                <CardTemplateIcon icon={tpl.icon} /> {t(tpl.title_key)}
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
