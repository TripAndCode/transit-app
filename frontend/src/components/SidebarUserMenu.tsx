import { useId, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useLogout, useSession } from "../api/auth";
import { useConfig } from "../api/config";
import { useTheme } from "../styles/useTheme";
import type { Theme } from "../styles/theme";
import { LOCALE_NAMES, SUPPORTED_LOCALES, type Locale } from "../i18n";
import { useLocaleSwitch } from "../i18n/useLocaleSwitch";
import { Z_INDEX } from "../styles/zIndex";
import { Spinner } from "./Spinner";
import { useToast } from "./ui/toastContext";
import { usePopoverDismiss } from "../hooks/usePopoverDismiss";
import "./SidebarUserMenu.css";

const THEME_OPTIONS = ["system", "light", "dark"] as const satisfies readonly Theme[];
const THEME_OPTION_LABEL_KEYS: Record<Theme, string> = {
  system: "common.theme_system",
  light: "common.theme_light",
  dark: "common.theme_dark",
};

const popItemStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  width: "100%",
  minHeight: 44,
  padding: "7px 9px",
  borderRadius: "var(--radius)",
  fontSize: 12,
  color: "var(--text-secondary)",
  textDecoration: "none",
  border: "none",
  cursor: "pointer",
  font: "inherit",
  textAlign: "left",
};

/** The chosen row reads as chosen, not just as aria-checked: the check is the
 *  only cue a sighted user gets that "system" is active when it currently
 *  resolves to the same theme they could pick explicitly. It carries no fill,
 *  so the fill stays the one cue for the row under the pointer or keyboard. */
const chosenMark = <Check size={14} aria-hidden="true" />;

const separatorStyle: CSSProperties = { height: 1, margin: "6px 0", background: "var(--border-soft)" };

/** A visible heading over a set of choices in the menu, which also names
 *  the set for assistive tech. */
const groupLabelStyle: CSSProperties = {
  padding: "6px 9px 2px",
  fontSize: "var(--text-xs)",
  color: "var(--text-tertiary)",
};

/** Sidebar footer control: gathers Live, sign-in, language and theme into
 *  one avatar-trigger popover, following the standard "user menu" pattern
 *  instead of a row of bare icons wrapping across two lines. */
export function SidebarUserMenu() {
  const { t, i18n } = useTranslation();
  const { data: config, isLoading: configLoading } = useConfig();
  const { data: session, isLoading: sessionLoading } = useSession();
  const [theme, setTheme] = useTheme();
  const toast = useToast();
  const logout = useLogout();
  const languageLabelId = useId();
  const [switchTarget, setSwitchTarget] = useState<Locale | null>(null);
  const appearanceLabelId = useId();
  const [open, setOpen] = useState(false);
  const { pending: switchingLocale, switchTo } = useLocaleSwitch(() => toast.show(t("common.language_switch_error")));
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  usePopoverDismiss(open, ref, (reason) => {
    setOpen(false);
    if (reason === "escape") triggerRef.current?.focus();
  });

  if (sessionLoading || configLoading) return null;

  const current = (i18n.resolvedLanguage ?? "ja") as Locale;
  const displayName = session ? session.name || session.email : t("common.guest");
  const initial = displayName.slice(0, 1).toUpperCase();

  return (
    <div ref={ref} style={{ position: "relative", margin: "4px 10px 0" }}>
      {open && (
        <div
          role="menu"
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: "calc(100% + 6px)",
            background: "var(--bg-surface)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "var(--radius-lg)",
            boxShadow: "var(--el-2)",
            padding: 6,
            zIndex: Z_INDEX.dropdown,
          }}
        >
          {config?.auth_enabled &&
            (session ? (
              <>
                <Link role="menuitem" to="/me" onClick={() => setOpen(false)} className="sidebar-user-menu-item" style={popItemStyle}>
                  <span>{t("account.title")}</span>
                </Link>
                <div role="separator" style={separatorStyle} />
              </>
            ) : (
              <Link role="menuitem" to="/login" onClick={() => setOpen(false)} className="sidebar-user-menu-item" style={popItemStyle}>
                <span>{t("common.admin_login")}</span>
              </Link>
            ))}
          <div role="group" aria-labelledby={languageLabelId}>
            <div id={languageLabelId} style={groupLabelStyle}>
              {t("common.language_aria")}
            </div>
            {SUPPORTED_LOCALES.map((lng) => {
              const loading = switchingLocale && lng === switchTarget;
              return (
                // aria-disabled rather than disabled: disabling the focused
                // button would drop keyboard focus out of the open menu.
                <button
                  key={lng}
                  type="button"
                  role="menuitemradio"
                  lang={lng}
                  aria-checked={lng === current}
                  aria-busy={loading}
                  aria-disabled={loading}
                  onClick={() => {
                    if (lng === current || switchingLocale) return;
                    setSwitchTarget(lng);
                    void switchTo(lng);
                  }}
                  className="sidebar-user-menu-item"
                  style={loading ? { ...popItemStyle, cursor: "default" } : popItemStyle}
                >
                  <span>{LOCALE_NAMES[lng]}</span>
                  {loading ? <Spinner size={12} inline /> : lng === current && chosenMark}
                </button>
              );
            })}
          </div>
          {/* Three states, not a two-way toggle: "system" has to be reachable
              and distinguishable from whichever theme it currently resolves
              to. menuitemradio (not radio) because these live inside a menu,
              where radio is not a permitted child role. */}
          <div role="group" aria-labelledby={appearanceLabelId}>
            <div id={appearanceLabelId} style={groupLabelStyle}>
              {t("common.theme_aria")}
            </div>
            {THEME_OPTIONS.map((option) => (
              <button
                key={option}
                type="button"
                role="menuitemradio"
                aria-checked={theme === option}
                onClick={() => setTheme(option)}
                className="sidebar-user-menu-item"
                style={popItemStyle}
              >
                <span>{t(THEME_OPTION_LABEL_KEYS[option])}</span>
                {theme === option && chosenMark}
              </button>
            ))}
          </div>
          {config?.auth_enabled && session && (
            <>
              <div role="separator" style={separatorStyle} />
              <button
                type="button"
                role="menuitem"
                aria-busy={logout.isPending}
                aria-disabled={logout.isPending}
                onClick={() => {
                  if (logout.isPending) return;
                  logout.mutate(undefined, { onSuccess: () => window.location.assign("/welcome") });
                }}
                className="sidebar-user-menu-item"
                style={logout.isPending ? { ...popItemStyle, cursor: "default" } : popItemStyle}
              >
                <span>{t("account.logout")}</span>
                {logout.isPending && <Spinner size={12} inline />}
              </button>
              {logout.isError && (
                <p role="alert" style={{ margin: "4px 9px", fontSize: "var(--text-xs)", color: "var(--text-secondary)" }}>
                  {t("account.logout_error")}
                </p>
              )}
            </>
          )}
        </div>
      )}
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("nav.account_menu")}
        onClick={() => setOpen((v) => !v)}
        className="sidebar-user-trigger"
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          gap: 9,
          padding: 8,
          borderRadius: "var(--radius-lg)",
          border: "1px solid transparent",
          cursor: "pointer",
          font: "inherit",
          color: "var(--text-primary)",
          textAlign: "left",
        }}
      >
        <span
          style={{
            width: 26,
            height: 26,
            borderRadius: "50%",
            flexShrink: 0,
            background: "var(--accent-soft)",
            color: "var(--accent-strong)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: "var(--text-xs)",
            fontWeight: 700,
          }}
        >
          {initial}
        </span>
        <span style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 12, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {displayName}
          </div>
          <div style={{ fontSize: "var(--text-xs)", color: "var(--text-tertiary)" }}>
            {t("common.account_summary", { language: LOCALE_NAMES[current], theme: t(THEME_OPTION_LABEL_KEYS[theme]) })}
          </div>
        </span>
        <span
          aria-hidden
          style={{
            color: "var(--text-tertiary)",
            fontSize: "var(--text-xs)",
            transform: open ? "rotate(180deg)" : "none",
            transition: "transform var(--transition)",
          }}
        >
          &#9662;
        </span>
      </button>
    </div>
  );
}
