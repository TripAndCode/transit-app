import { Outlet } from "react-router-dom";
import { PendingNavLink } from "../../components/navPending";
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
import { usePendingApprovalCount } from "./pendingApprovals";
import { AlertCenter } from "./AlertCenter";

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

export function AdminLayout() {
  const { t } = useTranslation();
  // Users who can sign in but cannot use the AI features yet -- the one
  // admin queue that builds up silently, so it gets a badge rather than
  // waiting to be discovered on the users page.
  const approvals = usePendingApprovalCount();

  return (
    <div style={{ display: "flex", minHeight: "100%", flex: 1 }}>
      <nav
        aria-label={t("admin.nav.label")}
        style={{
          width: 190,
          borderRight: "1px solid var(--border-soft)",
          padding: "20px 0",
          flexShrink: 0,
        }}
      >
        {NAV_GROUPS.filter((group) => group.items.length > 0).map(({ groupKey, items }) => (
          <div key={groupKey}>
            <p
              style={{
                margin: "12px 0 4px",
                padding: "0 20px",
                fontSize: "var(--text-xs)",
                fontWeight: 600,
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                color: "var(--text-tertiary)",
              }}
            >
              {t(`admin.nav.group.${groupKey}`)}
            </p>
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {items.map(({ to, end, labelKey, Icon, badge }) => {
                const count = badge === "approvals" ? approvals : 0;
                return (
                  <li key={to}>
                    <PendingNavLink
                      to={to}
                      end={end}
                      style={({ isActive }) => ({
                        display: "flex",
                        alignItems: "center",
                        gap: 10,
                        padding: "9px 20px",
                        textDecoration: "none",
                        color: isActive ? "var(--accent-strong)" : "var(--text-secondary)",
                        fontWeight: isActive ? 600 : 400,
                        fontSize: 14,
                        background: isActive ? "var(--accent-soft)" : "transparent",
                        borderLeft: `3px solid ${isActive ? "var(--accent)" : "transparent"}`,
                      })}
                    >
                      <Icon size={16} strokeWidth={1.6} aria-hidden="true" style={{ flexShrink: 0, opacity: 0.85 }} />
                      {t(labelKey)}
                      {count > 0 && (
                        <span
                          data-testid="nav-badge"
                          style={{
                            marginLeft: "auto",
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
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <main style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <header
          style={{
            display: "flex",
            justifyContent: "flex-end",
            alignItems: "center",
            padding: "8px 20px",
            borderBottom: "1px solid var(--border-soft)",
            flexShrink: 0,
          }}
        >
          <AlertCenter />
        </header>
        {/* Positioned so a page's Drawer can pin itself to this area's right edge. */}
        <div style={{ flex: 1, minWidth: 0, position: "relative" }}>
          <Outlet />
        </div>
      </main>
    </div>
  );
}
