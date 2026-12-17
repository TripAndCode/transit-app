import { useState } from "react";
import type { TFunction } from "i18next";
import { Trans, useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useConfig } from "../api/config";
import { useAgencies } from "../api/hooks";
import { readLastAgency } from "../api/lastAgency";
import ON_TIME from "../api/onTimeDefault.json";
import { DEFAULT_WINDOW } from "../api/onTimeDefault";
import { toJstISO } from "../api/scope";
import { DataSourceCredits } from "../components/DataSourceCredits";
import { LegalLinks } from "../components/LegalLinks";
import { PublicTopBar } from "../components/PublicTopBar";
import { onTimeSentence } from "../components/definitionSentences";
import METHODOLOGY from "../components/methodology.json";
import { contentLocale } from "../i18n/contentLocale";
import { useDocumentLocale } from "../i18n/useDocumentLocale";
import { formatDate } from "../utils/format";
import { CtaLink } from "./landing/CtaLink";
import { agencyFacts, onTimeWindowText } from "./landing/welcomeFacts";
import "./LandingPage.css";

type Screen = { label: string; body: string } & ({ slug: string } | { to: string } | { plain: true });

const SCREENS: Screen[] = [
  { slug: "pulse", label: "nav.pulse", body: "landing.screens.pulse" },
  { slug: "routes", label: "nav.routes", body: "landing.screens.routes" },
  { slug: "time", label: "nav.time", body: "landing.screens.time" },
  { slug: "why", label: "nav.why", body: "landing.screens.why" },
  { slug: "compare", label: "nav.compare", body: "landing.screens.compare" },
  { slug: "live", label: "nav.live", body: "landing.screens.live" },
  { to: "/places", label: "landing.screens.places_label", body: "landing.screens.places" },
  { to: "/corridors", label: "landing.screens.corridors_label", body: "landing.screens.corridors" },
  { slug: "bus-town", label: "nav.bus-town", body: "landing.screens.bus_town" },
  { plain: true, label: "landing.screens.snapshot_label", body: "landing.screens.snapshot" },
];

const METHOD_STEPS = [
  { title: "landing.method.collect_title", body: "landing.method.collect_body" },
  { title: "landing.method.match_title", body: "landing.method.match_body" },
  { title: "landing.method.publish_title", body: "landing.method.publish_body" },
] as const;

/** The welcome page: what the app answers, what each screen tells you and how
 *  its figures are made. Every number on it is read from the agency list or
 *  the app's own on-time default, never a sample, and none is shown until it
 *  has been read. */
export function LandingPage() {
  const { t } = useTranslation();
  useDocumentLocale([t("nav.about")]);
  const year = new Date().getFullYear();
  return (
    <div className="landing-shell">
      <PublicTopBar />
      <main className="landing-main">
        <section className="landing-hero" aria-labelledby="landing-title">
          <h1 id="landing-title" className="landing-hero__title">
            {t("nav.about")}
          </h1>
          <p className="landing-hero__subtitle">{t("landing.subtitle")}</p>
          <p className="landing-hero__lead">{t("landing.lead")}</p>
          <WelcomeFacts />
          <CtaLink className="btn btn--primary landing-hero__cta" />
        </section>
        <ScreenList />
        <MethodSection />
      </main>
      <footer className="landing-footer">
        <p className="landing-footer__disclaimer">{t("landing.footer.disclaimer")}</p>
        <LegalLinks className="landing-footer__links" />
        <DataSourceCredits className="landing-footer__credits" />
        <p className="landing-footer__copyright">{t("landing.footer.copyright", { year, name: t("header.app_title") })}</p>
      </footer>
    </div>
  );
}

function registeredValue(registered: number, places: string[], t: TFunction): string {
  if (places.length === 0) return String(registered);
  return t("landing.facts.registered_value", { count: registered, places: places.join(t("common.list_separator")) });
}

/** The agency list's own coverage, and the on-time window every default
 *  figure uses. The window needs no request, so it shows even when the list
 *  cannot be read. */
function WelcomeFacts() {
  const { t } = useTranslation();
  const agencies = useAgencies();
  const facts = agencies.data == null ? null : agencyFacts(agencies.data);
  const basis: string[] = [];
  if (facts != null) {
    basis.push(t("landing.facts.basis_asof", { date: formatDate(toJstISO(new Date(agencies.dataUpdatedAt))) }));
    if (facts.earlier > 0) basis.push(t("landing.facts.basis_earlier", { count: facts.earlier }));
    if (facts.undated > 0) basis.push(t("landing.facts.basis_undated", { count: facts.undated }));
  }
  basis.push(t("landing.facts.basis_coverage"));
  return (
    <>
      <dl className="landing-facts">
        {facts != null && (
          <div className="landing-facts__item">
            <dt>{t("landing.facts.registered_label")}</dt>
            <dd>
              {registeredValue(
                facts.registered,
                facts.prefectures.map((key) => t(key)),
                t,
              )}
            </dd>
          </div>
        )}
        {facts?.newest != null && (
          <div className="landing-facts__item">
            <dt>{t("landing.facts.observed_label", { date: formatDate(facts.newest) })}</dt>
            <dd>{String(facts.observedThrough)}</dd>
          </div>
        )}
        <div className="landing-facts__item">
          <dt>{t("landing.facts.on_time_label", { preset: t(`definitionMeta.preset.${ON_TIME.default_preset}`) })}</dt>
          <dd>{onTimeWindowText(DEFAULT_WINDOW, t)}</dd>
        </div>
      </dl>
      <ul className="landing-facts__basis">
        {basis.map((sentence) => (
          <li key={sentence}>{sentence}</li>
        ))}
      </ul>
    </>
  );
}

/** Each screen with the one question it answers. An agency's screens open
 *  for the agency the reader last chose, while the list still has it;
 *  otherwise "/", where the reader chooses one. */
function ScreenList() {
  const { t } = useTranslation();
  const agencies = useAgencies();
  const [stored] = useState(readLastAgency);
  const agencyId = stored != null && agencies.data?.some((a) => a.agency_id === stored) ? stored : null;
  return (
    <section className="landing-card" aria-labelledby="landing-screens">
      <h2 id="landing-screens" className="landing-card__title">
        {t("landing.screens.heading")}
      </h2>
      <p className="landing-card__lead">{t("landing.screens.lead")}</p>
      <ul className="landing-screens">
        {SCREENS.map((screen) => (
          <li key={screen.label} className="landing-screens__row">
            {"plain" in screen ? (
              <span className="landing-screens__name">{t(screen.label)}</span>
            ) : "to" in screen ? (
              <Link className="landing-screens__name" to={screen.to}>
                {t(screen.label)}
              </Link>
            ) : (
              <Link className="landing-screens__name" to={agencyId == null ? "/" : `/agencies/${agencyId}/${screen.slug}`}>
                {t(screen.label)}
              </Link>
            )}
            <span className="landing-screens__body">{t(screen.body)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function MethodSection() {
  const { t, i18n } = useTranslation();
  const version = useConfig().data?.method_version;
  const onTime = onTimeSentence(
    {
      preset: ON_TIME.default_preset,
      late_tolerance_sec: DEFAULT_WINDOW.late_sec,
      early_tolerance_sec: DEFAULT_WINDOW.early_sec,
    },
    t,
  );
  return (
    <section className="landing-card" aria-labelledby="landing-method">
      <h2 id="landing-method" className="landing-card__title">
        {t("landing.method.heading")}
      </h2>
      <ol className="landing-method">
        {METHOD_STEPS.map((step) => (
          <li key={step.title} className="landing-method__step">
            <h3 className="landing-method__title">{t(step.title)}</h3>
            <p className="landing-method__body">{t(step.body)}</p>
          </li>
        ))}
      </ol>
      <p className="landing-method__note">{onTime}</p>
      {version != null && <p className="landing-method__note">{t("landing.method.version", { version })}</p>}
      <p className="landing-method__note">
        <Trans
          t={t}
          i18nKey="landing.method.corrections"
          components={{
            // eslint-disable-next-line jsx-a11y/anchor-has-content -- Trans fills the link text from the translation
            policy: <a href={METHODOLOGY[contentLocale(i18n)]} target="_blank" rel="noreferrer" />,
          }}
        />
      </p>
    </section>
  );
}
