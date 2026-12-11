import { useRef, useState, type CSSProperties } from "react";
import { useLocation, useMatch, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAgencies } from "../api/hooks";
import { useAgencyId } from "../api/useAgencyId";
import type { Agency } from "../api/types";
import { onActivateKey } from "../utils/a11y";
import { Z_INDEX } from "../styles/zIndex";
import { agencySwitchHref } from "../routes/destinations";
import { usePopoverDismiss } from "../hooks/usePopoverDismiss";
import { searchKey } from "../utils/searchText";

// Module-scope pure function rather than an in-render IIFE — see
// eslint.config.js's manual-memoization ban comment for why this shape is
// preferred over an inline immediately-invoked function expression.
function filterAgencies(agencies: Agency[] | undefined, filter: string): Agency[] {
  if (!agencies) return [];
  const q = searchKey(filter);
  if (!q) return agencies;
  return agencies.filter((a) => searchKey(a.agency_name).includes(q));
}

const FIELD_TRIGGER_STYLE: CSSProperties = {
  background: "var(--bg-surface)",
  color: "var(--text-primary)",
  border: "1px solid var(--border-subtle)",
  borderRadius: "var(--radius)",
  padding: "6px 12px",
  minWidth: 0,
  width: "100%",
  textAlign: "left",
};

/** A picker given a `className` is dressed by it in every state, and its
 *  trigger then carries none of the field's own chrome. */
export function AgencyPicker({ className, menuClassName }: { className?: string; menuClassName?: string } = {}) {
  const { t } = useTranslation();
  const { data: agencies, isLoading } = useAgencies();
  const navigate = useNavigate();
  const location = useLocation();
  const tabMatch = useMatch("/agencies/:agencyId/*");
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const currentId = useAgencyId();
  const current = agencies?.find((a) => a.agency_id === currentId);

  usePopoverDismiss(open, ref, (reason) => {
    setOpen(false);
    setFilter("");
    if (reason === "escape") triggerRef.current?.focus();
  });

  const filtered = filterAgencies(agencies, filter);

  if (isLoading) {
    return (
      <span className={className} style={{ color: "var(--text-tertiary)" }}>
        {t("common.loading_agencies")}
      </span>
    );
  }

  if (!agencies || agencies.length === 0) {
    return (
      <span className={className} style={{ color: "var(--text-tertiary)" }}>
        {t("header.agency_picker_empty")}
      </span>
    );
  }

  // Single agency: static label, no dropdown
  if (agencies.length === 1) {
    return <strong className={className}>{agencies[0].agency_name}</strong>;
  }

  function selectAgency(id: number) {
    setOpen(false);
    setFilter("");
    navigate(agencySwitchHref(id, tabMatch?.params["*"], location.search));
  }

  return (
    <div ref={ref} className={className} style={{ position: "relative" }}>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        style={className ? undefined : FIELD_TRIGGER_STYLE}
      >
        <span className="agency-picker__name">{current?.agency_name ?? t("header.agency_picker_placeholder")}</span>
        <span className="agency-picker__caret" style={{ float: "right", color: "var(--text-tertiary)" }}>
          ▾
        </span>
      </button>
      {open && (
        <div
          className={menuClassName}
          style={{
            position: "absolute",
            top: "calc(100% + 4px)",
            left: 0,
            right: 0,
            background: "var(--bg-surface)",
            border: "1px solid var(--border-subtle)",
            borderRadius: "var(--radius)",
            boxShadow: "var(--el-2)",
            zIndex: Z_INDEX.dropdown,
            overflow: "hidden",
          }}
        >
          <input
            // eslint-disable-next-line jsx-a11y/no-autofocus -- search field of a just-opened picker dropdown; focusing it is the expected UX
            autoFocus
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t("common.search_placeholder")}
            style={{ width: "100%", border: "none", borderBottom: "1px solid var(--border-soft)", borderRadius: 0 }}
          />
          <div role="listbox" style={{ maxHeight: 280, overflowY: "auto" }}>
            {filtered.map((a) => (
              <div
                key={a.agency_id}
                role="option"
                aria-selected={a.agency_id === currentId}
                tabIndex={0}
                onClick={() => selectAgency(a.agency_id)}
                onKeyDown={onActivateKey(() => selectAgency(a.agency_id))}
                style={{
                  padding: "8px 12px",
                  cursor: "pointer",
                  background: a.agency_id === currentId ? "var(--accent-soft)" : "transparent",
                }}
              >
                {a.agency_name}
                {a.capability_tier === "basic" && (
                  <span style={{ display: "block", fontSize: "var(--text-xs)", color: "var(--text-tertiary)" }}>
                    {t("capability.basic.label")}
                  </span>
                )}
              </div>
            ))}
            {filtered.length === 0 && (
              <div style={{ padding: 12, color: "var(--text-tertiary)" }}>{t("common.no_match")}</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
