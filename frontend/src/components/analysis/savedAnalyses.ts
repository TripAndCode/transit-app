import { withStorage, writeStorage } from "../../utils/safeStorage";

type SavedAnalysis = { id: string; agencyId: number; title: string; query: string; savedAt: string };
const STORAGE_ID = "transit.savedAnalyses.v1";
export function readAnalyses(): SavedAnalysis[] {
  return withStorage("localStorage", (storage) => {
    const value: unknown = JSON.parse(storage.getItem(STORAGE_ID) ?? "[]");
    if (!Array.isArray(value)) return [];
    return value.filter((v): v is SavedAnalysis => v && typeof v.id === "string" && Number.isInteger(v.agencyId) && typeof v.title === "string" && typeof v.query === "string" && typeof v.savedAt === "string");
  }, []);
}

/** Deletes a saved analysis. Returns whether it was persisted -- `false`
 *  (rather than throwing) when localStorage is unavailable, e.g. private
 *  browsing or a full quota. */
export function deleteAnalysis(id: string): boolean {
  return writeStorage("localStorage", STORAGE_ID, JSON.stringify(readAnalyses().filter((r) => r.id !== id)));
}
