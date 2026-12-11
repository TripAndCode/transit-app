import { Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import { COARSE_POINTER_QUERY, useMediaQuery } from "../hooks/useMediaQuery";
import { modifierKeyLabel } from "../utils/platform";
import { openCommandPalette } from "./commandPaletteEvents";
import { RailTooltip } from "./RailTooltip";
import "./railSearch.css";

/** The rail's way into the command palette. The pill shows a short label
 *  because the full placeholder does not fit beside the shortcut at rail
 *  width; the accessible name stays the full placeholder, which contains it. */
export function RailSearch({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const coarse = useMediaQuery(COARSE_POINTER_QUERY);
  const label = t("topbar.ask_placeholder");
  return (
    <div className={collapsed ? "rail-search rail-search--collapsed" : "rail-search"}>
      <RailTooltip collapsed={collapsed} label={label}>
        <button
          type="button"
          className={collapsed ? "rail-search__icon" : "rail-search__pill"}
          aria-label={label}
          aria-keyshortcuts="Meta+K Control+K"
          onClick={() => openCommandPalette()}
        >
          <Search size={collapsed ? 18 : 16} strokeWidth={1.75} aria-hidden />
          {!collapsed && <span className="rail-search__label">{t("nav.search")}</span>}
          {!collapsed && !coarse && (
            <span className="rail-search__kbd-group" aria-hidden>
              {[modifierKeyLabel(), "K"].map((key) => (
                <kbd key={key} className="rail-search__kbd">
                  {key}
                </kbd>
              ))}
            </span>
          )}
        </button>
      </RailTooltip>
    </div>
  );
}
