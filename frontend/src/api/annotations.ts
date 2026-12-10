import { keepPreviousData, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost } from "./client";
import { useLocalizedQuery } from "./hooks";
import type { AnnotationsResponse, ScopedAnnotationsResponse } from "./types";

/** The annotations an agency's charts draw over [from, to], with `route`'s
 *  notes when one route is in scope. Localized: a weather mark carries its
 *  source's attribution in the request's language. */
export function useAnnotations(agencyId: number | null, from: string | null, to: string | null, route: string | null) {
  const params = new URLSearchParams();
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  if (route) params.set("route", route);
  return useLocalizedQuery({
    queryKey: ["annotations", agencyId, from, to, route],
    queryFn: ({ signal }) => apiGet<AnnotationsResponse>(`/api/${agencyId}/annotations?${params.toString()}`, { signal }),
    enabled: agencyId != null && !!from && !!to,
    placeholderData: keepPreviousData,
  });
}

/** The annotations at a place or along a corridor over [from, to]. Localized for
 *  the weather attribution, like the agency read. */
export function useScopedAnnotations(
  kind: "place" | "corridor",
  id: string | number | null,
  from: string | null,
  to: string | null,
) {
  const params = new URLSearchParams();
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  const base = kind === "place" ? "places" : "corridors";
  return useLocalizedQuery({
    queryKey: ["annotations", "scoped", kind, id, from, to],
    queryFn: ({ signal }) =>
      apiGet<ScopedAnnotationsResponse>(`/api/${base}/${encodeURIComponent(String(id))}/annotations?${params.toString()}`, {
        signal,
      }),
    enabled: id != null && id !== "" && !!from && !!to,
    placeholderData: keepPreviousData,
  });
}

/** A note's content, as an admin writes it. A route note names its route's
 *  code in `scope_id`; an agency note names none. */
export type NoteInput = {
  scope: "agency" | "route";
  scope_id: string | null;
  start_date: string;
  end_date: string;
  title: string;
  body: string;
};

/** Mutation: create a note for `agencyId`, or replace one's content when `id` is set. */
export function useSaveNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, agencyId, body }: { id: number | null; agencyId: number; body: NoteInput }) =>
      id == null
        ? apiPost("/api/admin/annotations", { ...body, agency_id: agencyId })
        : apiPatch(`/api/admin/annotations/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["annotations"] }),
  });
}

export function useDeleteNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: number }) => apiDelete(`/api/admin/annotations/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["annotations"] }),
  });
}
