# Frozen snapshots

English | [日本語](snapshots.ja.md)

A snapshot stores the figures a screen showed, with their method stamp, so its link
shows exactly those figures after any later re-analyze. The Export menu's share link
is only the current URL. The [methodology](../methodology.en.md#snapshots)
states the same contract for readers.

## Who does what

- **Admins take snapshots.** The council report, the Routes table and a route's page
  each have an Export menu whose "Create snapshot" stores the screen as asked for and
  copies the link, `/s/{id}`. An admin's print of the council report takes one too
  ([On paper](#on-paper)).
- **The monthly delivery** takes one council report snapshot per agency and month and
  emails the workbook it exports
  ([deploy-standalone.en.md](../deploy-standalone.en.md#11-deliver-the-digest-and-the-monthly-report)).
- **Anyone holding the link reads it,** signed in or not (`GET /api/snapshots/{id}`
  and `/today`). The id is 128 random bits, and a bad, unknown or deleted id gets the
  same 404.
- **Admins list and delete** them ([admin-control-room.md](admin-control-room.md#snapshots)).

## What is stored

One `snapshots` row (`db/migrations/0092_snapshots.up.sql`): the `screen`
(`council_report`, `route_table` or `route_page`), the resolved `params` with explicit
dates, the `payloads`, the method version, and an optional title and note.

`payloads` holds the responses the screen drew:

- **`report`:** the endpoint's response once per language, each with its `definition`
  (`DefinitionMeta`), since the server writes the council report's prose. The two
  must match apart from the prose and `rendered_at`, or the create answers 409 and
  stores nothing.
- **`routes`**, **`credit`** and a Routes table's side panels.
- **A route's page,** in place of `report`: the route lists the summary card ranks
  from, and the route's targets and delay by stop on its variant.

The server computes every payload through the screen endpoint's own function, such as
`render_report`. A create request names only the screen, agency and query. A payload over 1 MiB is refused with 413.

## The page

`/s/{id}` sits outside the app shell and draws the stored responses with the live
screens' own components. It never asks a live endpoint for a frozen figure. A
conditions panel comes first: the stamp, a line saying later re-analysis does not
change the figures, every condition they were computed under (one the data did not use
is struck through), the basis, and the folded definition.

A Routes table shows the top ten and a button for every stored route. Its rows are not
links, since a live page would show today's figures.

A route's page (`frontend/src/pages/RoutePageSnapshot.tsx`) freezes the summary card,
the performance targets and the delay at each stop. The map, the day's trips and the
comparison with the previous period read live data, so the page omits them and says
so. 

## On paper

An admin's "Print / Save as PDF" on the council report takes a snapshot, the same
create the Export menu sends, and prints its link in the page's foot.

- The link prints only when the stored response in the page's language equals the one
  on the page, apart from the serving time (`printSnapshot.ts`). Otherwise the print
  has no link and the screen says the figures changed.
- A print is never held back. A refused create (409 or 413), a network failure, or a
  wait over `PRINT_SNAPSHOT_WAIT_MS` (20 s) still prints, without a link.
- A new scope, a new response or leaving the report cancels the print
  (`CouncilPrint.tsx`).
- Only the council report's admin print takes one.

## Office files

A council report snapshot downloads as a workbook or three slides from
`GET /api/snapshots/{id}/export?format=xlsx|pptx&lang=ja|en` (Japanese unless
`lang=en`), for anyone holding the id.

- The files come from the stored response in that language, never live data.
- The layout is the live export's ([reports-tab.md](reports-tab.md#excel-and-powerpoint)).
  An old snapshot has no `corridors` sheet.
- Another screen's snapshot or an unknown id gets 404. A stored report the export can
  no longer read gets 422.

## Compared with today

A Routes table's or council report's page has a "Compare with today's figures" tab. It
asks `GET /api/snapshots/{id}/today` only when opened, which replays the stored
`params` through `render_report`, then marks every stored route against today's. A route's page, or a query the current code refuses, answers
`not_computable`. An agency no longer listed
answers `agency_removed`.

- Only what the page prints is compared, at its printed precision
  (`snapshotCompare.ts`): the Routes table's figure columns matched by route, the
  council report's headline tiles and its corridors. A figure missing on one side counts
  as moved.
- Each side's method version and on-time definition sit above the figures, and the
  page says when a difference may come from the method.
- `SNAPSHOT_TODAY_LIMIT` (10 a minute) is stricter than `DEFAULT_LIMIT` (60 a minute,
  `api/middleware/ratelimit.py`), since the endpoint computes on a public path.

## Where the code lives

- `api/routers/snapshots.py`: create, read, `/today`, export and the admin list.
- `frontend/src/pages/SnapshotPage.tsx`, `printSnapshot.ts` and `snapshotCompare.ts`.
