import { useTranslation } from "react-i18next";
import {
  Building2,
  Users,
  Activity,
  Route,
  Workflow,
  LayoutDashboard,
  MessageCircle,
  BarChart3,
  ScrollText,
  ToggleLeft,
  ArrowLeftRight,
  FlaskConical,
  Ticket,
  Gauge,
  type LucideIcon,
} from "lucide-react";
import { PendingNavLink } from "../../components/navPending";
import { RailTooltip } from "../../components/RailTooltip";
import { otherNavProps } from "../../components/railLinkStyles";
import { usePendingApprovalCount } from "./pendingApprovals";

type NavItem = { to: string; end?: boolean; labelKey: string; Icon: LucideIcon; badge?: "approvals" };

/** Grouped by what an operator is doing, not by which table backs the page:
 *  running the service, managing who can use it, governing it, reading about
 *  it. A group with no destinations yet is declared here but not rendered —
 *  a heading with nothing under it reads as a broken nav. */
const NAV_GROUPS: readonly { groupKey: string; items: readonly NavItem[] }[] = [
  {
    groupKey: "operations",
    items: [
      { to: "/admin", end: true, labelKey: "admin.nav.board", Icon: LayoutDashboard },
      { to: "/admin/agencies", labelKey: "admin.nav.agencies", Icon: Building2 },
      { to: "/admin/ops", labelKey: "admin.nav.ops", Icon: Activity },
      { to: "/admin/ask", labelKey: "admin.nav.ask_ops", Icon: MessageCircle },
      { to: "/admin/usage", labelKey: "admin.nav.usage", Icon: BarChart3 },
      { to: "/admin/transfers", labelKey: "admin.nav.transfers", Icon: ArrowLeftRight },
      { to: "/admin/corridors", labelKey: "admin.nav.corridors", Icon: Route },
      { to: "/admin/experiments", labelKey: "admin.nav.experiments", Icon: FlaskConical },
      { to: "/admin/ridership", labelKey: "admin.nav.ridership", Icon: Ticket },
    ],
  },
  {
    groupKey: "people",
    items: [{ to: "/admin/users", labelKey: "admin.nav.users", Icon: Users, badge: "approvals" }],
  },
  {
    groupKey: "governance",
    items: [
      { to: "/admin/audit", labelKey: "admin.nav.audit", Icon: ScrollText },
      { to: "/admin/flags", labelKey: "admin.nav.flags", Icon: ToggleLeft },
    ],
  },
  {
    groupKey: "reference",
    items: [
      { to: "/admin/architecture", labelKey: "admin.nav.architecture", Icon: Workflow },
      { to: "/model", labelKey: "admin.nav.model", Icon: Gauge },
    ],
  },
];

/** The admin destinations as the app rail draws them on admin screens: the
 *  desktop rail (expanded or collapsed) and the phone sheet (`inSheet`). */
export function AdminRailNav({
  collapsed,
  inSheet,
  onNavigate,
}: {
  collapsed: boolean;
  inSheet: boolean;
  onNavigate?: () => void;
}) {
  const { t } = useTranslation();
  // Users who can sign in but cannot use the AI features yet -- the one
  // admin queue that builds up silently, so it gets a badge rather than
  // waiting to be discovered on the users page.
  const approvals = usePendingApprovalCount();
  const linkProps = otherNavProps(collapsed, inSheet);

  return (
    <nav aria-label={t("admin.nav.label")} style={{ display: "flex", flexDirection: "column", marginTop: 16 }}>
      {NAV_GROUPS.filter((group) => group.items.length > 0).map(({ groupKey, items }, groupIndex) => (
        <div
          key={groupKey}
          style={{ display: "flex", flexDirection: "column", marginTop: groupIndex === 0 ? 0 : collapsed ? 8 : 14 }}
        >
          {!collapsed && (
            <div
              style={{
                padding: "0 22px",
                marginBottom: 4,
                fontSize: "var(--text-xs)",
                fontWeight: 700,
                color: "var(--text-tertiary)",
                letterSpacing: "0.04em",
              }}
            >
              {t(`admin.nav.group.${groupKey}`)}
            </div>
          )}
          {items.map(({ to, end, labelKey, Icon, badge }) => {
            const label = t(labelKey);
            const count = badge === "approvals" ? approvals : 0;
            // The pill and the dot are visual only; the count reaches a
            // screen reader through the link's name in both rail states.
            const name = count > 0 ? t("admin.nav.users_awaiting", { label, count }) : label;
            return (
              <RailTooltip key={to} collapsed={collapsed} label={name}>
                <PendingNavLink
                  to={to}
                  end={end}
                  aria-label={collapsed || count > 0 ? name : undefined}
                  onClick={() => onNavigate?.()}
                  {...linkProps}
                >
                  <span
                    style={{ position: "relative", display: "inline-flex", marginTop: collapsed ? 0 : 2, flexShrink: 0 }}
                  >
                    <Icon size={18} strokeWidth={1.5} aria-hidden="true" />
                    {collapsed && count > 0 && (
                      <span
                        data-testid="nav-badge-dot"
                        aria-hidden="true"
                        style={{
                          position: "absolute",
                          top: -2,
                          right: -3,
                          width: 7,
                          height: 7,
                          borderRadius: 999,
                          background: "var(--accent)",
                          boxShadow: "0 0 0 2px var(--bg-surface)",
                        }}
                      />
                    )}
                  </span>
                  {!collapsed && <span>{label}</span>}
                  {!collapsed && count > 0 && (
                    <span
                      data-testid="nav-badge"
                      aria-hidden="true"
                      style={{
                        marginLeft: "auto",
                        alignSelf: "center",
                        fontSize: "var(--text-xs)",
                        fontWeight: 600,
                        borderRadius: 999,
                        padding: "0 7px",
                        background: "var(--surface-2)",
                        color: "var(--text-secondary)",
                      }}
                    >
                      {count}
                    </span>
                  )}
                </PendingNavLink>
              </RailTooltip>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
