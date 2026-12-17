import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useSession } from "../../api/auth";

/** The dashboard link. Every visitor reaches the dashboard, so only the
 *  wording follows the session: a signed-in visitor is told to open it,
 *  anyone else that it needs no sign-in. */
export function CtaLink({ className }: { className?: string }) {
  const { t } = useTranslation();
  const { data: session } = useSession();
  return (
    <Link to="/" className={className}>
      {t(session ? "landing.hero.open_dashboard" : "landing.hero.view_dashboard")}
    </Link>
  );
}
