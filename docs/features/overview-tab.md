# Overview tab

English | [日本語](overview-tab.ja.md)

Serves the reader who wants the agency's period at a glance: how service ran, and what changed. Pulse
is the default landing at `/agencies/:agencyId/pulse`. Each figure here has a full home elsewhere:
routes on Routes, hours and the trend on Time, weekday against weekend on Compare
([analysis-tab.md](analysis-tab.md)). The realtime map is Live ([map-tab.md](map-tab.md)).

## What the screen shows

Three full-width tiers, each figure once:

- **Verdict block.** A story sentence judges the headline against the trailing reference, plus a note
  on the latest day and any annotation covering it.
- **Tier 1.** The average delay through the period's last day with data, one comparison line and a
  basis sentence ("Based on N observations on D days."), beside "Average delay by day".
- **Tier 2.** The heaviest hour, the count of routes averaging a set number of minutes late, "By service
  day" and "Delay concentration".
- **Tier 3.** Routes to check: the first five rows of the Routes table, worst average delay first.

Rules the layout keeps:

- Every link to another screen carries the current scope.
- The period is stated once, in the scope bar. A card names its window only when the last day with data
  falls short of the period's end.
- No feed status on Pulse. The shell's `DataFreshness` strip is the one place for it.
- Concentration stays here: no Routes sort ranks by share of total delay. The card shows the top five
  routes and the movers. Clicking opens the top 20 with a Lorenz curve and the definition.
- A scope condition the summary reports unused (`scope_applied`) greys out once it differs from default.
- The empty state shows when the range has no headline observations, concentration routes or day-type
  split.
- A first-visit tour stores `transit.pulseTourSeen`. Each fact card has an ⓘ popover linking the manual.

## Trailing reference

The agency's usual level: the headline's figure over the 90 days ending the day before the period, under
the same scope. The comparison line, story sentence and neutral chip (better, about the same, worse) all
come from it.

- A change under 0.1 min or 5% is about the same (`storySentence.ts`). When either average is below 0
  min, nothing is judged, since a lower figure is no longer better.
- A withheld reference shows its reason with no sentence or chip.

| Reason | When |
|---|---|
| `insufficient_days` | The feed has data on fewer than four fifths of the window's selected days. |
| `insufficient_samples` | Fewer than 100 observations. |
| `no_data` | Nothing observed. |
| `not_aggregated` | A time band together with a routes filter. |

- The fact cards and the concentration card take no reference.
- `pipeline/reports/reference.py` holds the window and rules. Routes and the route page read the same
  module. The reference reads Postgres only and survives when the rest of the summary degrades.

## Day types

"By service day" compares the period's day types, slowest against fastest, and links to Compare.

- Each date is filed under the timetable its agency's calendar runs that day, by a majority of trips
  (`pipeline/day_types.py`), never under the observation's `service_type`. Where the calendar is silent,
  Sunday or a holiday is 日祝, Saturday 土曜 and any other day 平日.
- A feed with one Saturday-and-Sunday timetable splits into 平日 and 土日祝. Every other feed splits into
  平日, 土曜 and 日祝.
- A day type with under 3 days or 1,000 observations is `insufficient` and left out.

## Route labels

`routeDisplayName.ts` and `RouteLabel` are the only code that names a route. A route missing from the static routes reads 「名称未登録の系統」 with its ID.

## Request path

- `GET /api/{agency_id}/overview/summary` returns every module in one payload
  (`compute_overview_summary`, `pipeline/reports/overview.py`). It reads aggregates, and scans
  ClickHouse only where none fit: the heaviest hour under a routes filter, a time band whose edges fall
  inside an hour, or an agency whose band aggregate is not built. A failed scan nulls only the fields
  that depend on it.
- Routes to check calls `GET /api/{agency_id}/reports/route_table?sort=avg&limit=5` after the summary
  answers, so both list the same routes.

Code: `frontend/src/tabs/OverviewTab.tsx`, `components/OverviewHeroRow.tsx`,
`components/overview/HeadlineReference.tsx`, `pipeline/reports/overview.py`.
