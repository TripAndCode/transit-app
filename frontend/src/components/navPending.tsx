import { addTransitionType, use, useState, useTransition, type MouseEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate, useResolvedPath, type NavLinkProps } from "react-router-dom";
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

/** NavLink's own rule for when a link is active: the location is its path,
 *  or, unless `end`, a path below it. Both are compared as written, without
 *  NavLink's percent-encoding of the target, so a target must be plain ASCII. */
function pathIsActive(location: string, target: string, end: boolean, caseSensitive: boolean): boolean {
  const here = caseSensitive ? location : location.toLowerCase();
  const path = caseSensitive ? target : target.toLowerCase();
  const slashAt = path !== "/" && path.endsWith("/") ? path.length - 1 : path.length;
  return here === path || (!end && here.startsWith(path) && here.charAt(slashAt) === "/");
}

/** A NavLink that navigates through the nearest NavPendingProvider, marking
 *  itself busy until its screen arrives; `spinner={false}` leaves the mark
 *  to the progress bar where the link's layout has no room for one. A
 *  modified click (new tab, new window) stays the browser's.
 *
 *  `current` marks the link active on a screen filed under it that its own
 *  route does not match; it is then `aria-current="true"`, since the page
 *  shown is not the one the link leads to. A caller that passes it gets a
 *  plain Link that works out its own active state, so following the link off
 *  that screen keeps the same anchor, and keyboard focus with it, where
 *  swapping to a NavLink would mount a new one. */
export function PendingNavLink({
  to,
  onClick,
  children,
  spinner = true,
  current,
  ...rest
}: Omit<NavLinkProps, "to" | "children"> & { to: string; children: ReactNode; spinner?: boolean; current?: boolean }) {
  const nav = use(NavPendingContext);
  const { pathname } = useLocation();
  const target = useResolvedPath(to, { relative: rest.relative }).pathname;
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
  if (current === undefined) {
    return (
      <NavLink {...rest} {...shared}>
        {body}
      </NavLink>
    );
  }
  const {
    className,
    style,
    end = false,
    caseSensitive = false,
    "aria-current": ariaCurrent = "page",
    ...linkRest
  } = rest;
  const onRoute = pathIsActive(pathname, target, end, caseSensitive);
  const isActive = current || onRoute;
  const state = { isActive, isPending: false, isTransitioning: false };
  const ownClass =
    typeof className === "function"
      ? className(state)
      : [className, isActive ? "active" : null].filter(Boolean).join(" ") || undefined;
  return (
    <Link
      {...linkRest}
      {...shared}
      aria-current={onRoute ? ariaCurrent : current ? "true" : undefined}
      className={ownClass}
      style={typeof style === "function" ? style(state) : style}
    >
      {body}
    </Link>
  );
}
