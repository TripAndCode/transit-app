# Welcome page (`/welcome`)

English | [日本語](welcome-page.ja.md)

The public About page: what the app measures, on which feeds, what each screen
answers, and how the figures are made. Read this before changing the page, its
top bar, or the sign-in guards that decide who lands where.

## What the page shows

The page renders outside the app shell, under its own public top bar. The bar
holds the brand, Help, About this app, the language switch and "Choose an
agency". That last one forgets the stored agency and opens `/`.

The page is written for the reader `audience.md` names. It has four parts:

- **Hero.** The title, a subtitle, a lead, the facts below and one call to
  action. The call to action always opens the dashboard at `/`. Only its
  wording follows the session: "Open the dashboard" when signed in, otherwise
  "View the dashboard (no sign-in needed)". Sign-in is for administrators, so
  the hero carries no sign-in note.
- **Each screen and what it answers.** One line per screen. An agency's screens
  open for the agency the reader last chose, if the list still has it, or for
  the only agency there is. Otherwise they open `/`, where the reader picks one.
  Places and Corridors span every agency and link to `/places` and `/corridors`.
  Snapshots are named but not linked, since a snapshot is reached from the
  figure it saves.
- **How the figures are made.** Three steps, collect, match and publish, say what
  an observation is: the delay prediction each feed last sent for each stop,
  compared with the timetable, not an observed passing time. Under them come the default on-time sentence, the current
  method version and a link to the methodology and corrections policy in the
  reader's language. The version line is left out when the server sends none.
- **Footer.** The disclaimer, the legal links, the data-source credits and the
  copyright.

## Every figure is read, never a sample

Nothing on the page is a fixture or an estimate. Its figures come from three
places:

- **The agency list** (`GET /api/agencies`). It gives the number of registered
  agencies, and their prefectures when every agency maps to one. It also gives
  how many are still updating, by the agency picker's own rule (`hasStopped`).
- **The on-time default** (`onTimeDefault.json`): the window every default
  figure uses. It needs no request, so it shows even when the agency list
  cannot be read. The agency figures are then left out, never shown as zero.
- **The app's config** (`GET /api/config`): the current method version.

A count never stands alone. Sentences under the facts give the basis:

- the list's as-of date, in Japan time, whenever the list loaded;
- how many agencies have stopped updating, only when there are some;
- how many have no observation day, only when there are some;
- that any operator in Japan that publishes GTFS-RT can be added, always.

## Ways back to it

- Signing out, from the account page or the sidebar's user menu, reloads onto
  `/welcome`.
- The sidebar's "Other" section links "About this app" here. The phone's More
  sheet shares that section.
- The login card's wordmark and the legal pages' header link here.
- The agency picker's footer links here.

## Who gets sent here

No guard sends a visitor here. The app shell renders for every visitor, signed
in or not, and waits on neither the session nor the config. A shared link opens
the same view for anyone. A signed-out visitor at `/` gets the same agency
picker as anyone, which says no sign-in is needed.

Two pages still require sign-in:

- `/admin/*`, behind `RequireAdmin`. A signed-out visitor goes to
  `/login?next=<path+query+fragment>`, so signing in returns them to the page
  they asked for. A signed-in non-admin goes to `/`.
- The account page, `/me`. A signed-out visitor goes to `/login?next=/me`.

The session behind those guards stays fresh:

- A request the API refuses with `401 {"detail": "auth required"}` refetches the
  session (`authExpiry.ts`), so the guards decide again. This covers a session
  that expired in an open tab.
- `GET /api/me` answers a signed-out caller with `200` and a `null` body, so no
  page logs a refused request. The client reads `null` or a `401` as signed out.
  Every other `/api/me/*` route refuses a signed-out caller.

## Where the code lives

- `frontend/src/pages/LandingPage.tsx`: the page, its facts, the screen list and
  the method section.
- `frontend/src/pages/landing/welcomeFacts.ts`: reduces the agency list to the
  page's figures and words the on-time window.
- `frontend/src/pages/landing/CtaLink.tsx`: the call to action.
- `frontend/src/components/PublicTopBar.tsx`: the top bar.
- `frontend/src/components/RequireAdmin.tsx` and `frontend/src/api/authExpiry.ts`:
  the admin guard and the session refetch.

Strings live under `landing.*` and `public_bar.*`. The page reuses existing keys
where it can: `nav.*` for screen names, `definitionMeta.preset.*` for the
on-time preset, `header.app_title` for the brand.

## How to verify

1. Signed out, open `/welcome`. Expect "View the dashboard (no sign-in needed)"
   in the hero and no sign-in note.
2. Signed out, open a deep link such as
   `/agencies/1/routes?routes=12&sort=on_time`. Expect that view at that exact
   URL, with no detour through `/login` or `/welcome`.
3. As an admin, choose "About this app" in the sidebar. Expect "Open the
   dashboard".
4. Sign out from the account page. Expect `/welcome`.
5. With a stored agency, choose Routes in the screen list. Expect that agency's
   Routes. Choose "Choose an agency", come back and choose Routes again. Expect
   `/`.
6. At 360px wide, in both languages, expect no sideways scroll and every top-bar
   control at least 44px tall.

Tests: `LandingPage.test.tsx`, `LandingPage.css.test.ts`, `welcomeFacts.test.ts`,
`PublicTopBar.test.tsx`, `PublicTopBar.css.test.ts`, `main.readerAccess.test.tsx`
and `authExpiry.test.ts` under `frontend/src/`, and `tests/api/test_app_meta.py`.
