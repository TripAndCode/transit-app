# Welcome page (`/welcome`)

English | [日本語](welcome-page.ja.md)

The audience job ([audience.md](audience.md)): a newcomer learns what the app measures, on which feeds, what
each screen answers and how the figures are made, then opens the dashboard unsigned.

## What the page shows

The page renders outside the app shell under its own public top bar (brand, Help, About this app, language
switch, "Choose an agency", which forgets the stored agency and opens `/`), in four parts:

- **Hero:** title, lead, the facts below and one call to action that always opens `/`; its wording follows
  the session: "Open the dashboard" signed in, otherwise "View the dashboard (no sign-in needed)".
- **Screens:** one line per screen. An agency's screens open for the last-chosen agency if the list still has it,
  or the only agency; otherwise `/`. Places and Corridors link to `/places` and
  `/corridors`. Snapshots are named, not linked.
- **Figures:** collect, match, publish. An observation is the delay prediction a feed last sent
  for a stop, compared with the timetable, not an observed passing time. Then the default on-time sentence, the
  method version (omitted if the server sends none) and the methodology link.
- **Footer:** disclaimer, legal links, credits.

## Every figure is read, never a sample

Figures come from `GET /api/agencies` (agency count, prefectures when all map to one, how many have stopped
updating by the picker's `hasStopped` rule), `onTimeDefault.json` (the default on-time window, which needs no
request, so it shows even when the list cannot be read; agency figures are then left out, never zero) and
`GET /api/config` (method version).

A count never stands alone: a basis sentence gives the list's as-of date in Japan time and, only when there are
some, how many agencies have stopped updating or have no observation day. It always says any Japanese operator
publishing GTFS-RT can be added.

## Who gets sent here

Signing out reloads onto `/welcome`. The sidebar's "Other" section (and phone More sheet), the login card's
wordmark, the legal pages and the picker's footer link here.

No guard sends a visitor here: the app shell renders for everyone, and a shared link opens the same view. Two
areas require sign-in:

- `/admin/*` behind `RequireAdmin`: signed out goes to `/login?next=<path+query+fragment>`, a signed-in non-admin
  to `/`.
- `/me`: signed out goes to `/login?next=/me`.

A `401 {"detail": "auth required"}` refetches the session (`authExpiry.ts`), so an expired tab re-decides.
`GET /api/me` answers a signed-out caller `200` with a `null` body, so no page logs a refusal.

## Where the code lives

- `frontend/src/pages/LandingPage.tsx`, with `landing/welcomeFacts.ts` (figures, on-time wording) and
  `landing/CtaLink.tsx`.
- `frontend/src/components/PublicTopBar.tsx`, `RequireAdmin.tsx` and `frontend/src/api/authExpiry.ts`.

Strings live under `landing.*` and `public_bar.*`. Tests sit beside these files (`LandingPage.test.tsx`,
`welcomeFacts.test.ts`, `PublicTopBar.test.tsx`, `main.readerAccess.test.tsx`, `authExpiry.test.ts`) and in
`tests/api/test_app_meta.py`.
