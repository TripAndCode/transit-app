# Frozen snapshots

English | [日本語](snapshots.ja.md)

A snapshot stores the figures a screen showed, with their method stamp, so its link shows exactly
those figures after any later re-analyze. The Export menu's share link is only the current URL, and
after a rebuild it shows the new figures. A citation links to a snapshot when a quoted number has to
stay the number that was quoted.

Read this page before you change what a snapshot stores, how its page draws it, or how it prints
or exports. The [methodology](../methodology.en.md#snapshots) states the same contract for readers.

## Who does what

- **Admins take snapshots.** The council report, the Routes table and a route's own page each have
  an Export menu. An admin's menu adds "Create snapshot" under "Admins only". It stores the screen
  as asked for and copies the link, `/s/{id}`. An admin's print of the council report takes one too
  ([On paper](#on-paper)).
- **The monthly delivery** takes one council report snapshot per agency and month, titled
  `月次配信 <YYYY-MM>` (`Monthly delivery <YYYY-MM>`), with no creator. It emails the workbook the
  snapshot exports ([deploy-standalone.en.md](../deploy-standalone.en.md#11-deliver-the-digest-and-the-monthly-report)).
  A retry for the same month reuses it.
- **Anyone holding the link reads it**, signed in or not. `GET /api/snapshots/{id}` and its `/today`
  need no session.
  - The id is 128 random bits (`secrets.token_urlsafe(16)`), and nothing lists ids to a non-admin.
  - A malformed, unknown or deleted id gets the same 404.
  - The read also carries the agency's `capability_tier`, derived at read time and never stored, so
    the page can word a basic agency's missing figures without the agency catalogue.
- **Admins list and delete** them through `/api/admin/snapshots`
  ([admin-control-room.md](admin-control-room.md#snapshots)). A snapshot stays until an admin
  deletes it. Each create and delete is in the audit log.

## What is stored

One `snapshots` row (`db/migrations/0092_snapshots.up.sql`):

| Column | Holds |
|---|---|
| `screen` | `council_report`, `route_table` or `route_page` |
| `params` | the resolved scope, with explicit dates even when the request used the default window, plus the screen's own options. A route page's names its one route and the variant it showed. |
| `payloads` | the responses the screen drew (below) |
| `method_version`, `agency_name`, `created_at`, `created_by` | the stamp and who took it |
| `title`, `note` | optional, up to 200 and 2000 characters |

`payloads` holds:

- **`report`**: the screen endpoint's response, once per language, each with its `definition`
  (`DefinitionMeta`). Both languages are stored because the server writes the council report's prose.
  Everything but the prose (`text`) and the serving time (`rendered_at`) must match between the two,
  or the create answers 409 and stores nothing.
- **`routes`** and **`credit`**: the agency's route catalogue, so rows keep their labels, and the
  open-data credit per language.
- **A Routes table's side panels**: headway quality, stored only when the table is sorted by on-time,
  and the performance standards, per language. The `headway` panel has no prose, so it is stored once,
  not per language.
- **A route's page**, in place of `report`: the agency's route lists the summary card ranks from, and
  per language the route's targets and its delay by stop on its variant, with the line geometry dropped.
  The same 409 rule applies between languages.
  - The route lists (`ranking`, `on_time`, `worst_5min`) are stored at the length the live page asks
    for, the client's `REPORT_ROWS_MAX`, so the card's rank and figures match the live page. Their
    figures are the same in every language, so each is computed and stored once, without `text`.

The server computes every payload itself, through the same function the screen's endpoint runs, such
as `render_report`. A create request names only the screen, the agency and the query, and any other
field is refused.

- A route page's query names exactly one route, and may name its variant. The report screens'
  options are refused on it, and a variant is refused on any other screen.
- A payload over 1 MiB serialized is refused with 413.

## The page

`/s/{id}` sits outside the app shell and draws the stored responses with the live screens' own
components. It never asks a live endpoint for a frozen figure. Its share menu copies the page's
link, and the council report's also offers [Office files](#office-files).

A conditions panel comes before any figure, in a calm tone rather than as a warning:

- the stamp, such as "Created 2026-11-09 14:05 JST, method 2026.11.0", and a line saying later
  re-analysis does not change the figures;
- every condition the figures were computed under, operator first. A condition the screen's data did
  not use is struck through, where the live scope bar greys it instead;
- the basis in sentences: method, on-time window, what the values are, and for a Routes table its
  observation floor and the routes it left out or kept;
- a methodology link and the definition block, folded.

The observed days are not stored, so the panel does not state them.

A Routes table is headed by what its sort ranks, with how many routes met the conditions. It shows
the top ten and a button for every stored route. The table leaves out the observations and early-rate
columns. Rows are not links, since a route's live page would
show today's figures. The side panels draw from their stored responses. A snapshot taken before they
were stored says in one line that they are not part of it.

### A route's page

`frontend/src/pages/RoutePageSnapshot.tsx` draws a route's page with the live page's parts, in the
reader's language.

- **Frozen:** the summary card and its figures, the performance targets with their verdicts, and the
  delay at each stop with the segment where it grows most. Picking a stop moves the selection; no
  figure changes.
- **Not stored, and said so:** the map, the day's trips and the comparison with the previous period
  read live data. The page draws none of them and says so in one line, so today's data never sits
  beside frozen figures.
- **No live links.** The card's links to the route's reports are left out, and the variant picker is disabled.
- **The conditions list strikes nothing through.** Each panel honours its own part of the scope, so no
  one panel speaks for the page.

## On paper

An admin's print of the council report traces to stored data. Each press of its "Print / Save as PDF"
button takes a snapshot, the same create the Export menu sends. The button waits while it is taken.
The print then puts the link in the page's foot, above the print time:
"Snapshot: https://…/s/{id} (method 2026.11.0)".

- **The link only when the figures match.** After the create, the print reads the snapshot back and
  prints the link only when the stored response in the page's language equals the one on the page,
  all but the serving time (`printSnapshot.ts`). A page loaded before a rebuild prints without a link,
  says the figures changed after it opened, and leaves the snapshot in the admin list.
- **Never held back.** A refused create (409 or 413), a network failure, or a create and read that take
  longer than `PRINT_SNAPSHOT_WAIT_MS` (20 s) still print, without a link, and the screen says so calmly. A
  live-scanned scope is the likeliest to go without one. The wait is bounded for the reader's sake.
- **Called off when the view changes.** A new scope, a new response or leaving the report while the
  snapshot is taken cancels the print, since the page is no longer the one asked for.
- **One line, one response.** The foot line stays only while the page shows the response it was checked
  against (`CouncilPrint.tsx`). A print the browser starts on its own (Ctrl+P) takes no snapshot.
- **Nowhere else.** A non-admin's print, a snapshot page's print and the Routes table's print take
  none. The delay record prints none either, because its readers mostly have no account. Whether
  anyone may take one, rate-limited, is not decided.

The foot line goes through `printFootSlot.ts` into a slot in `PrintFrame`'s footer.

## Office files

A council report snapshot downloads as an Excel workbook or three PowerPoint slides from
`GET /api/snapshots/{id}/export?format=xlsx|pptx&lang=ja|en`, Japanese unless `lang=en`. Anyone
holding the id may download them.

- The files come from the stored response in that language, its stored credit and the snapshot's
  agency name, never from live data.
- Every sheet's header and every slide's footer name the snapshot id beside the method version. The
  workbook also says when the snapshot was taken.
- The layout is the live export's ([reports-tab.md](reports-tab.md#excel-and-powerpoint)). A snapshot
  taken before the corridor section existed has no `corridors` sheet, and its second slide says so.
- Another screen's snapshot or an unknown id gets the read's 404. A stored report in a shape the
  export can no longer read gets a 422 that says so, never a server error.

## Compared with today

A Routes table's or council report's page has two tabs, "Snapshot" and "Compare with today's figures".
It asks `GET /api/snapshots/{id}/today` only once the reader opens the second tab, then marks every
stored route against today's. The stored figures never change, and the side panels stay on the first tab.

A route's page offers no comparison. Its `/today` answers `not_computable`, because the endpoint
answers one report and a route's page is several responses.

- **Like for like.** The endpoint replays the stored `params`, with their resolved dates, through
  `render_report` in the reader's language. A query the current code refuses answers `not_computable`.
  An agency no longer listed answers `agency_removed`. Both come as `{"report": null, "unavailable": ...}`. The page says either calmly.
- **What is compared.** Only what the page prints, at its printed precision, never prose
  (`snapshotCompare.ts`):
  - the Routes table's figure columns, rows matched by route. A route on one side only is marked
    "only in the snapshot" or "only today". Only when a side reached its row limit does the page add
    that the route may have moved past the limit;
  - the council report's headline tiles, read from the same table as the tiles (`councilTiles.ts`). The
    early-departure tile counts only when the snapshot's definition names a threshold;
  - the council report's corridors, matched by corridor id. A section that could not be read is not
    evidence of removed corridors;
  - a figure missing on one side counts as moved. The side panels are never compared.
- **Both sides named.** Each side's method version, build time and on-time definition sit above the
  figures. When the method or the on-time window differs, the page says a difference may come from
  the method rather than the data.
- **Cost.** The endpoint computes on a public path, so it is held to `SNAPSHOT_TODAY_LIMIT`, stricter
  than the snapshot read's `DEFAULT_LIMIT` (`api/middleware/ratelimit.py`).
  - `SNAPSHOT_TODAY_LIMIT` is 10 a minute. `DEFAULT_LIMIT` is 60 a minute.
  - Five-minute compute caches sit behind `/today`: the Routes table's computation and the agencies board
    behind the council verdict.
  - The page reuses one answer for five minutes and asks again on a language switch. A caller over the limit gets a calm note to
  wait, with no retry button.

## Where the code lives

- `api/routers/snapshots.py`: create, read, `/today`, export, and the admin list.
- `frontend/src/pages/SnapshotPage.tsx` and `RoutePageSnapshot.tsx`: the page.
- `frontend/src/components/analysis/printSnapshot.ts`: the print's create and check.
- `frontend/src/components/snapshotCompare.ts`: what the comparison counts.
