import { useEffect, useRef, useState, type FocusEvent as ReactFocusEvent, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router-dom";
import { Camera, Download, FileSpreadsheet, Link2, Presentation, Printer, Image as ImageIcon } from "lucide-react";
import type { Scope } from "../api/scope";
import { createSnapshot, type SnapshotSpec } from "../api/snapshots";
import { useIsAdmin } from "../api/useIsAdmin";
import { contentLocale } from "../i18n/contentLocale";
import { buildCsv, downloadCsv, triggerBlobDownload, type CsvColumn } from "./analysis/csv";
import { svgToPngBlob } from "./exportPng";
import { menuItems, nextMenuItem } from "./menuKeys";
import { usePopoverDismiss } from "../hooks/usePopoverDismiss";

type CsvExportSpec<T> = {
  filenameBase: string;
  rows: T[];
  columns: CsvColumn<T>[];
  ctx?: Scope | null;
  /** Extra rows appended after the `buildCsv` block -- for a tab whose "one"
   *  export genuinely combines more than one table (e.g. the reports tab's
   *  trend + ranking sections). Build each with `buildCsv` too. */
  extraRows?: unknown[][];
  /** The rows aren't the screen's settled figures yet: the item stays
   *  reachable but downloads nothing. */
  disabled?: boolean;
};

type ExportMenuProps<T> = {
  /** Element wrapping the tab's primary chart. Its first descendant `<svg>`
   *  is rasterized for the PNG export. Omitted -> no PNG item. */
  svgContainerRef?: RefObject<HTMLElement | null>;
  pngFilenameBase?: string;
  /** A CSV built in the browser from the screen's rows. Omitted or `null`
   *  -> the CSV item is `fileLinks.csv`, or there is none. */
  csv?: CsvExportSpec<T> | null;
  /** Default `true`. */
  showPrint?: boolean;
  /** The screen a frozen snapshot would store, with the query its own report
   *  endpoint was asked. Omitted or `null` -> no snapshot item, which admins
   *  alone see even when given. */
  snapshot?: SnapshotSpec | null;
  /** The server endpoint that writes this screen as an Excel workbook and a
   *  PowerPoint deck, its `format` and `lang` left for the menu to add.
   *  Gives the PowerPoint item, and the Excel item unless `fileLinks.xlsx`
   *  is given. Omitted or `null` -> neither from here. */
  officeHref?: string | null;
  /** Files the server writes for this screen, each URL already carrying its
   *  `format`; the menu adds `lang`. `csv` is used only without a `csv`
   *  spec, and `xlsx` wins over `officeHref`'s Excel. Omitted or `null` ->
   *  neither item from here. */
  fileLinks?: { csv?: string; xlsx?: string } | null;
  /** Downloads a screen builds itself, listed after the built-in ones. An
   *  item that throws or rejects leaves the menu open and says the file
   *  could not be made. */
  items?: ExportMenuItem[];
  /** Default `true`. A screen whose URL does not reopen what it shows has no
   *  link to share. */
  showShareLink?: boolean;
};

export type ExportMenuItem = { id: string; label: string; onSelect: () => void | Promise<void> };

type Status = "idle" | "copied" | "fallback" | "pngFailed" | "downloadFailed" | "snapshotPending" | "snapshotCopied" | "snapshotFallback" | "snapshotFailed";

/**
 * A screen's export menu, in the same three groups on every screen:
 * downloads (PNG rasterized from the screen's primary SVG, CSV, the server's
 * Excel workbook and PowerPoint deck, then the screen's own `items`), then a
 * link to the exact current view and print unless the screen turns them off,
 * then for an admin a frozen snapshot -- a link to the figures the screen
 * shows now, which a later re-analyze does not change. The view link
 * is just the current location: every `useUrlState`/`useScope` key is
 * already in the URL.
 */
export function ExportMenu<T>({
  svgContainerRef,
  pngFilenameBase,
  csv,
  showPrint = true,
  snapshot,
  officeHref,
  fileLinks,
  items = [],
  showShareLink = true,
}: ExportMenuProps<T>) {
  const { t } = useTranslation("design");
  // A plain link sends the browser's Accept-Language, so the file names the
  // UI's language itself.
  const { t: tApp, i18n } = useTranslation();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Status>("idle");
  // The link a status line names: the current view's, or a new snapshot's.
  const [statusUrl, setStatusUrl] = useState("");
  // Overflow past a pane's left edge can't be scrolled back into view, so the
  // panel opens toward whichever side of its trigger has more room.
  const [alignStart, setAlignStart] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const fallbackInputRef = useRef<HTMLInputElement>(null);

  const currentUrl = `${window.location.origin}${location.pathname}${location.search}`;
  const lang = contentLocale(i18n);
  const csvHref = fileLinks?.csv ? withParams(fileLinks.csv, `lang=${lang}`) : null;
  const xlsxHref = fileLinks?.xlsx
    ? withParams(fileLinks.xlsx, `lang=${lang}`)
    : officeHref
      ? withParams(officeHref, `format=xlsx&lang=${lang}`)
      : null;
  const hasDownloads = svgContainerRef !== undefined || items.length > 0 || Boolean(csv || csvHref || xlsxHref);

  usePopoverDismiss(open, rootRef, (reason) => {
    setOpen(false);
    if (reason === "escape") triggerRef.current?.focus();
  });

  // A menu that opens without taking focus strands a keyboard user behind
  // the trigger, tabbing through the rest of the page to reach items that
  // are already on screen in front of them.
  useEffect(() => {
    if (!open) return;
    menuItems(panelRef.current)[0]?.focus();
  }, [open]);

  useEffect(() => {
    if (status === "fallback" || status === "snapshotFallback") fallbackInputRef.current?.select();
  }, [status]);

  function toggleMenu() {
    const trigger = triggerRef.current;
    if (!open && trigger) {
      const rect = trigger.getBoundingClientRect();
      const box = clippingBox(trigger);
      setAlignStart(rect.left + rect.right < box.left + box.right);
    }
    setOpen(!open);
  }

  function closeMenu() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function onMenuKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    const target = nextMenuItem(menuItems(panelRef.current), document.activeElement, event.key);
    if (!target) return;
    event.preventDefault();
    target.focus();
  }

  /** Copies `url`, or hands it over in a selectable input where the
   *  clipboard refuses. */
  async function copyLink(url: string, copied: "copied" | "snapshotCopied", fallback: "fallback" | "snapshotFallback") {
    setStatusUrl(url);
    const clipboard = navigator.clipboard;
    if (clipboard?.writeText) {
      try {
        await clipboard.writeText(url);
        setStatus(copied);
        return true;
      } catch {
        // fall through to the selectable-input fallback below -- some
        // browsers (and every non-secure origin) have no working Clipboard API.
      }
    }
    setStatus(fallback);
    return false;
  }

  async function handleCopyLink() {
    if (await copyLink(currentUrl, "copied", "fallback")) closeMenu();
  }

  async function handleSnapshot() {
    if (!snapshot) return;
    closeMenu();
    setStatus("snapshotPending");
    let url: string;
    try {
      url = `${window.location.origin}${(await createSnapshot(snapshot)).path}`;
    } catch {
      setStatus("snapshotFailed");
      return;
    }
    await copyLink(url, "snapshotCopied", "snapshotFallback");
  }

  function handleCsvClick() {
    if (!csv || csv.disabled) return;
    downloadCsv(csv.filenameBase, [...buildCsv(csv.rows, csv.columns, csv.ctx), ...(csv.extraRows ?? [])]);
    closeMenu();
  }

  async function handlePng() {
    const svg = svgContainerRef?.current?.querySelector("svg");
    if (!svg) return;
    const filename = `${(pngFilenameBase ?? "export").replace(/[^\w.-]/g, "_")}.png`;
    try {
      const blob = await svgToPngBlob(svg);
      triggerBlobDownload(blob, filename);
      closeMenu();
    } catch {
      setStatus("pngFailed");
    }
  }

  async function handleItem(item: ExportMenuItem) {
    try {
      await item.onSelect();
    } catch {
      setStatus("downloadFailed");
      return;
    }
    setStatus("idle");
    closeMenu();
  }

  function handlePrint() {
    closeMenu();
    window.print();
  }

  // Tab out of the last item and the menu is gone. Escape and an outside
  // click already close it, but neither fires when focus simply walks off the
  // end -- leaving a mounted `role="menu"` and an `aria-expanded="true"`
  // trigger describing something the user has left behind.
  function handleFocusOut(event: ReactFocusEvent<HTMLDivElement>) {
    if (!open) return;
    const next = event.relatedTarget;
    if (next instanceof Node && rootRef.current?.contains(next)) return;
    setOpen(false);
  }

  return (
    <div className={alignStart ? "export-menu export-menu--start" : "export-menu"} ref={rootRef} onBlur={handleFocusOut}>
      <button
        ref={triggerRef}
        type="button"
        className="btn btn--secondary btn--sm export-menu__trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggleMenu}
      >
        <Download size={13} aria-hidden="true" />
        {t("exportMenu")}
      </button>
      {open && (
        <div
          ref={panelRef}
          role="menu"
          // Programmatically focusable only: the menu container itself is
          // never a tab stop, but it owns the arrow-key handling for the
          // items inside it.
          tabIndex={-1}
          className="export-menu__panel"
          aria-label={t("exportMenu")}
          onKeyDown={onMenuKeyDown}
        >
          {hasDownloads && (
            <>
              <div role="group" aria-label={t("downloadGroup")}>
                <div className="export-menu__group-label" aria-hidden="true">
                  {t("downloadGroup")}
                </div>
                {svgContainerRef && (
                  <button type="button" role="menuitem" onClick={() => void handlePng()}>
                    <ImageIcon size={13} aria-hidden="true" />
                    {t("pngItem")}
                  </button>
                )}
                {csv ? (
                  <button type="button" role="menuitem" aria-disabled={csv.disabled || undefined} onClick={handleCsvClick}>
                    <Download size={13} aria-hidden="true" />
                    {t("csvItem")}
                  </button>
                ) : (
                  csvHref && (
                    <a role="menuitem" href={csvHref} download onClick={closeMenu}>
                      <Download size={13} aria-hidden="true" />
                      {t("csvItem")}
                    </a>
                  )
                )}
                {xlsxHref && (
                  <a role="menuitem" href={xlsxHref} download onClick={closeMenu}>
                    <FileSpreadsheet size={13} aria-hidden="true" />
                    {tApp("reports.export.xlsx")}
                  </a>
                )}
                {officeHref && (
                  <a role="menuitem" href={withParams(officeHref, `format=pptx&lang=${lang}`)} download onClick={closeMenu}>
                    <Presentation size={13} aria-hidden="true" />
                    {tApp("reports.export.pptx")}
                  </a>
                )}
                {items.map((item) => (
                  <button key={item.id} type="button" role="menuitem" onClick={() => void handleItem(item)}>
                    <Download size={13} aria-hidden="true" />
                    {item.label}
                  </button>
                ))}
              </div>
              {(showShareLink || showPrint) && <div role="separator" className="export-menu__sep" />}
            </>
          )}
          {showShareLink && (
            <button type="button" role="menuitem" onClick={() => void handleCopyLink()}>
              <Link2 size={13} aria-hidden="true" />
              {t("shareLink")}
            </button>
          )}
          {showPrint && (
            <button type="button" role="menuitem" onClick={handlePrint}>
              <Printer size={13} aria-hidden="true" />
              {t("print")}
            </button>
          )}
          {snapshot && <SnapshotItem onSelect={() => void handleSnapshot()} />}
        </div>
      )}
      {status === "copied" && <span role="status" className="export-menu__status">{t("copied")}</span>}
      {status === "pngFailed" && <span role="status" className="export-menu__status">{t("pngFailed")}</span>}
      {status === "downloadFailed" && <span role="status" className="export-menu__status">{t("downloadFailed")}</span>}
      {status === "snapshotPending" && <span role="status" className="export-menu__status">{t("snapshotPending")}</span>}
      {status === "snapshotFailed" && <span role="status" className="export-menu__status">{t("snapshotFailed")}</span>}
      {status === "snapshotCopied" && (
        <span role="status" className="export-menu__status">
          {t("snapshotCopied")} <a href={statusUrl}>{statusUrl}</a>
        </span>
      )}
      {(status === "fallback" || status === "snapshotFallback") && (
        <span className="export-menu__fallback">
          <label>
            {t(status === "fallback" ? "copyLinkFallback" : "snapshotFallback")}
            <input ref={fallbackInputRef} type="text" readOnly value={statusUrl} onFocus={(e) => e.currentTarget.select()} />
          </label>
        </span>
      )}
    </div>
  );
}

function withParams(base: string, params: string): string {
  return `${base}${base.includes("?") ? "&" : "?"}${params}`;
}

const CLIPS = new Set(["auto", "scroll", "hidden", "clip"]);

/** The horizontal extent of the nearest ancestor that cuts off what overflows
 *  it, or the window's. */
function clippingBox(el: HTMLElement): { left: number; right: number } {
  for (let node = el.parentElement; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (CLIPS.has(style.overflowX) || CLIPS.has(style.overflowY)) return node.getBoundingClientRect();
  }
  return { left: 0, right: window.innerWidth };
}

/** Freezing a screen's figures is an admin's act: the item and its group
 *  show only to one, and ask who the reader is only once the menu is open. */
function SnapshotItem({ onSelect }: { onSelect: () => void }) {
  const { t } = useTranslation("design");
  if (!useIsAdmin()) return null;
  return (
    <>
      <div role="separator" className="export-menu__sep" />
      <div role="group" aria-label={t("adminGroup")}>
        <div className="export-menu__group-label" aria-hidden="true">
          {t("adminGroup")}
        </div>
        <button type="button" role="menuitem" onClick={onSelect}>
          <Camera size={13} aria-hidden="true" />
          {t("snapshot")}
        </button>
      </div>
    </>
  );
}
