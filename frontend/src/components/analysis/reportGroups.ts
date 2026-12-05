import type { TFunction } from "i18next";

/** The report's display name, falling back to the raw identifier so an
 *  unrecognised type is still legible rather than blank. */
export function reportLabel(t: TFunction, type: string): string {
  return t(`reports.type.${type}`, { defaultValue: type });
}

export function reportDescriptionKey(type: string): string {
  return `reports.desc.${type}`;
}
