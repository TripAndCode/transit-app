# Welcome page (`/welcome`)

English | [日本語](welcome-page.ja.md)

Public page that says what the app answers, what each screen tells you and how
its figures are made. It renders outside `<App />` (`frontend/src/main.tsx`), so
it lays out its own column under the shared public top bar
(`frontend/src/components/PublicTopBar.tsx`): the brand, Help and About this
app, the language switch, and "Choose an agency", which forgets the stored
agency and opens `/`. Signed-in users still reach the page.

The page has one call to action, in the hero
(`frontend/src/pages/landing/CtaLink.tsx`). It goes to the dashboard (`/`),
which every visitor reaches; only the wording follows the session:

- **Signed in:** "Open the dashboard" (`landing.hero.open_dashboard`).
- **Anyone else, a session still loading included:** "View the dashboard (no
  sign-in needed)" (`landing.hero.view_dashboard`). The page asks nothing
  else of a reader: sign-in is for the site's administrators, so the hero
  carries no sign-in note.

## Every figure is read, never a sample

The page is written for the reader `docs/features/audience.md` names: someone
interested in transit or data who compares feeds nationwide and digs into delay
patterns. Its figures and versions come from three places only:

- **The agency list** (`GET /api/agencies`, `useAgencies`): how many agencies
  are registered, and in which prefectures when every agency maps to one, and
  how many are still updating by the agency picker's rule (`hasStopped` in
  `frontend/src/components/agencyDirectory.ts`), reduced in
  `frontend/src/pages/landing/welcomeFacts.ts`. Under them, one sentence each
  gives the list's as-of date (Japan time), how many agencies have stopped
  updating and how many have no observation day, so a count never stands
  alone.
- **The on-time default** (`frontend/src/api/onTimeDefault.json`): the window
  every default figure uses. It needs no request, so it shows even when the
  agency list cannot be read; the agency figures are then left out rather than
  shown as zero.
- **The app's config** (`GET /api/config`): the current method version
  (`method_version`).

Nothing on the page is a fixture, and nothing on it moves.

## Each screen and what it answers

One line per screen, each with the question it answers. An agency's screens
open for the agency the reader last chose (`readLastAgency`), while the agency
list still has it, or for the only agency there is; otherwise they open
`/`, where the reader chooses one.
Places and Corridors span every agency and link straight to `/places` and
`/corridors`. Snapshots are named but not linked, since a snapshot is reached
from the figure it saves.

## How the figures are made

Three steps (collect, match, publish) state what an observation is: the delay
prediction each feed last sent for each stop, compared with the timetable,
not an observed passing time. Under them sit the default on-time sentence
(`onTimeSentence`), the current method version from `GET /api/config`
(`method_version`, left out when the server does not send one), and a link to
the methodology and corrections policy in the reader's language.

## Ways back to it

- **Signing out** (`AccountPage` and the user menu in `SidebarUserMenu.tsx`) reloads onto `/welcome`.
- **The rail's "Other" section** (and the mobile More sheet, which shares it)
  links "About this app" to `/welcome`.
- **The login card's wordmark** links to `/welcome`.

## Who gets sent here

No guard sends a visitor here; only signing out and the links above do. The
app shell renders for every visitor, signed in or not, and no guard in front
of it waits on the session or the config: a shared
link opens the same view for anyone. A signed-out visitor at `/` gets the
same landing decision as anyone (`OnboardingGate`); its agency picker says
that no sign-in is needed and links back to this page.

Two guards remain, and both send a signed-out visitor to
`/login?next=<path+query+fragment>`, so signing in returns them to the page
they asked for:

- `RequireAdmin` (`frontend/src/components/RequireAdmin.tsx`) on `/admin/*`;
  a signed-in non-admin goes to `/` instead.
- The account page, `/me`.

A request the API refuses with `401 {"detail": "auth required"}` (a session
that expired in an open tab) refetches the session
(`frontend/src/api/authExpiry.ts`), so those guards decide again on a fresh
value.

The session probe itself, `GET /api/me`, answers a signed-out caller with
`200` and a `null` body, so no page logs a refused request. `fetchMe`
(`frontend/src/api/auth.ts`) reads `null` (or a `401`) as signed out. Every
other `/api/me/*` route refuses a signed-out caller.

## Key files

| File | Role |
|---|---|
| `frontend/src/pages/LandingPage.tsx` | Page shell: hero with the facts and the CTA, the screen list, the method, footer |
| `frontend/src/pages/LandingPage.css` | All of the page's own styling, reusing `global.css` tokens |
| `frontend/src/components/PublicTopBar.tsx` | The top bar over the welcome page |
| `frontend/src/pages/landing/welcomeFacts.ts` | Reduces the agency list to the page's figures, and words the on-time window |
| `frontend/src/pages/landing/CtaLink.tsx` | The CTA: its link and its wording for the session |
| `frontend/src/api/authExpiry.ts` | Refetches the session on an auth-required 401 |

## i18n

The page's own strings live under `landing.*`
(`frontend/src/i18n/locales/{ja,en}.json`): `landing.subtitle`, `landing.lead`,
`landing.facts.*`, `landing.screens.*`, `landing.method.*`, `landing.hero.*`
for the CTA and `landing.footer.*`. The top bar's two strings are
`public_bar.*`. The page reuses strings that already exist for the rest of the
app rather than duplicating them: `nav.about` for its heading, the `nav.*`
screen names, `definitionMeta.preset.*` for the on-time preset and
`header.app_title` for the brand.

## How to verify manually

1. With SSO configured, sign out and open `/welcome` — expect "View the
   dashboard (no sign-in needed)" in the hero and nowhere else, and no
   sign-in note or link in the hero.
2. Signed out, open a deep link such as
   `/agencies/1/routes?routes=12&sort=on_time` — expect that view at that
   exact URL, with no detour through `/login` or `/welcome`.
3. Sign in as an admin, then choose "About this app" in the rail — expect
   `/welcome` with "Open the dashboard".
4. Sign out from the account page — expect `/welcome`.
5. Open `/welcome` with a stored agency, then choose "Routes" in the screen
   list — expect that agency's Routes tab. Choose "Choose an agency" in the
   top bar, come back and choose "Routes" again — expect `/`.
6. At a 360px-wide viewport, in both languages — expect no sideways scroll,
   and every control in the top bar at least 44px tall.
7. Automated coverage: `frontend/src/pages/LandingPage.test.tsx`,
   `frontend/src/pages/LandingPage.css.test.ts`,
   `frontend/src/pages/landing/welcomeFacts.test.ts`,
   `frontend/src/components/PublicTopBar.test.tsx`,
   `frontend/src/components/PublicTopBar.css.test.ts`,
   `frontend/src/pages/AccountPage.test.tsx`,
   `frontend/src/pages/LoginPage.test.tsx`,
   `frontend/src/components/Sidebar.test.tsx`,
   `frontend/src/components/OnboardingGate.test.tsx`,
   `frontend/src/main.readerAccess.test.tsx`,
   `frontend/src/api/authExpiry.test.ts`,
   `tests/api/test_app_meta.py`.
