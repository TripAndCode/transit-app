import type { CSSProperties } from "react";
import "./sidebarOtherNav.css";

/** The current destination's fill and accent bar are the shared
 *  NavIndicator behind the links; a link itself only changes colour. */
export function railLinkStyle(collapsedFlag: boolean) {
  return ({ isActive }: { isActive: boolean }): CSSProperties => ({
    position: "relative",
    display: "flex",
    alignItems: collapsedFlag ? "center" : "flex-start",
    justifyContent: collapsedFlag ? "center" : "flex-start",
    gap: 12,
    padding: collapsedFlag ? "10px 0" : "10px 22px",
    color: isActive ? "var(--accent-strong)" : "var(--text-primary)",
    borderLeft: "3px solid transparent",
    textDecoration: "none",
    transition: "color var(--transition)",
  });
}

/** Layout only, for a secondary link on the desktop rail (the Other group,
 *  the admin groups, Back) -- its soft accent pill and hover come from
 *  sidebarOtherNav.css's `.other-nav-link`,
 *  since what can't go inline is the `:hover` rule and the `.active` class
 *  NavLink merges in automatically. */
function otherLinkStyle(collapsedFlag: boolean): CSSProperties {
  return {
    display: "flex",
    alignItems: collapsedFlag ? "center" : "flex-start",
    justifyContent: collapsedFlag ? "center" : "flex-start",
    gap: 12,
    margin: "0 8px",
    padding: collapsedFlag ? "10px 0" : "10px 14px",
    textDecoration: "none",
  };
}

/** `className`/`style` for a secondary rail link (the Other group, the admin
 *  groups, Back): the desktop rail's `.other-nav-link` pill, or the phone
 *  sheet's plain `railLinkStyle` row. In the sheet, `style` is `railLinkStyle`'s function,
 *  for a `NavLink`/`PendingNavLink` to call with its own `isActive`. */
export function otherNavProps(collapsedFlag: boolean, inSheet: boolean): { className?: string; style: CSSProperties | ReturnType<typeof railLinkStyle> } {
  return {
    className: inSheet ? undefined : "other-nav-link",
    style: inSheet ? railLinkStyle(collapsedFlag) : otherLinkStyle(collapsedFlag),
  };
}
