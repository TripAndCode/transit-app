import { addTransitionType, use, useState, useTransition, type MouseEvent, type ReactNode } from "react";
import { Link, NavLink, useNavigate, type NavLinkProps } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { isPlainLeftClick } from "../utils/clicks";
import { Spinner } from "./Spinner";
import { NavPendingContext } from "./navPendingContext";
import "./navPending.css";

/** Shows that a navigation is under way. The app keeps the outgoing screen
 *  painted while the next one's chunk loads, which reads as a click that did
 *  nothing; a navigation started here runs as a transition whose pending
 *  state draws a progress bar across the top until the new screen commits. */
export function NavPendingProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [isPending, startTransition] = useTransition();
  const [target, setTarget] = useState<string | null>(null);

  function go(to: string) {
    setTarget(to);
    startTransition(() => {
      addTransitionType("nav");
      return navigate(to);
    });
  }

  return (
    <NavPendingContext value={{ pendingTo: isPending ? target : null, go }}>
      {isPending && <div className="nav-progress" role="progressbar" aria-label={t("common.loading")} />}
      {/* Always mounted: a live region announces changes to its text, not its
          own arrival, so it has to exist before the navigation starts. */}
      <p className="nav-progress-status" role="status">
        {isPending ? t("common.loading") : ""}
      </p>
      {children}
    </NavPendingContext>
  );
}

const ACTIVE = { isActive: true, isPending: false, isTransitioning: false };

/** A NavLink that navigates through the nearest NavPendingProvider, marking
 *  itself busy until its screen arrives; `spinner={false}` leaves the mark
 *  to the progress bar where the link's layout has no room for one. A
 *  modified click (new tab, new window) stays the browser's. `current`
 *  marks the link active on a screen filed under it that its own route does
 *  not match. */
export function PendingNavLink({
  to,
  onClick,
  children,
  spinner = true,
  current = false,
  ...rest
}: Omit<NavLinkProps, "to" | "children"> & { to: string; children: ReactNode; spinner?: boolean; current?: boolean }) {
  const nav = use(NavPendingContext);
  const pending = nav?.pendingTo === to;
  const body = (
    <>
      {children}
      {pending && spinner && <Spinner size={12} style={{ marginLeft: "auto" }} />}
    </>
  );
  const shared = {
    to,
    "aria-busy": pending || undefined,
    onClick: (e: MouseEvent<HTMLAnchorElement>) => {
      onClick?.(e);
      if (!nav || e.defaultPrevented || !isPlainLeftClick(e)) return;
      e.preventDefault();
      nav.go(to);
    },
  };
  if (current) {
    const { className, style, end: _end, caseSensitive: _caseSensitive, ...linkRest } = rest;
    const ownClass = typeof className === "function" ? className(ACTIVE) : className;
    return (
      <Link
        {...linkRest}
        {...shared}
        aria-current="page"
        className={ownClass ? `${ownClass} active` : "active"}
        style={typeof style === "function" ? style(ACTIVE) : style}
      >
        {body}
      </Link>
    );
  }
  return (
    <NavLink {...rest} {...shared}>
      {body}
    </NavLink>
  );
}
