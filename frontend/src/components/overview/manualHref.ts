import type { TFunction } from "i18next";

/** The user manual's sections a figure can point to. Each anchor is the
 *  heading's slug in that locale's manual, kept in the locale files beside
 *  the copy (`help.anchor.*`), since the two manuals' headings differ. */
export type ManualSection = "pulse" | "delay_figures";

export function manualHref(section: ManualSection, t: TFunction): string {
  return `/help#${t(`help.anchor.${section}`)}`;
}
