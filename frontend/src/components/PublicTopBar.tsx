import { useTranslation } from "react-i18next";
import { Link, NavLink } from "react-router-dom";
import { clearLastAgency } from "../api/lastAgency";
import { LanguageToggle } from "./LanguageToggle";
import "./PublicTopBar.css";

/** The bar over the welcome page, which a reader sees before choosing an
 *  agency. "Choose an agency" forgets the remembered one first: "/" would
 *  otherwise send a returning reader straight back to that agency instead of
 *  the picker. */
export function PublicTopBar() {
  const { t } = useTranslation();
  return (
    <header className="public-bar">
      <Link to="/" className="public-bar__brand">
        <span className="public-bar__mark" aria-hidden="true">
          {t("header.app_title").slice(0, 1)}
        </span>
        {t("header.app_title")}
      </Link>
      <nav className="public-bar__nav" aria-label={t("public_bar.nav_label")}>
        <NavLink to="/help" end>
          {t("nav.help")}
        </NavLink>
        <NavLink to="/welcome" end>
          {t("nav.about")}
        </NavLink>
      </nav>
      <LanguageToggle />
      <Link to="/" className="btn btn--primary public-bar__choose" onClick={() => clearLastAgency()}>
        {t("public_bar.choose_agency")}
      </Link>
    </header>
  );
}
