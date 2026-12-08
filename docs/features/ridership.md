# Ridership data

Aggregate boardings and alightings per stop and time band, from an operator's or
city's IC-card extracts, a 乗降調査 (boarding survey) or an estimate. An admin
uploads them as CSV on the admin **Ridership data** page (`/admin/ridership`;
[admin-control-room.md](admin-control-room.md#ridership-data) lists its endpoints).
The parser is `pipeline/ridership_import.py` and per-route coverage is
`pipeline/ridership_coverage.py`.

## What is stored, and the k rule

The import holds aggregate counts only, never data about a person. Each import
keeps its provenance in `ridership_imports`: the source kind (IC, survey or
estimate), a label, the operator, the period it covers, who uploaded it and when,
and how many rows were kept, withheld and refused. Its rows go to
`ridership_observations`, one per cell: a stop, optionally a route, a day type or
the whole period, a time band, and the boardings and alightings counted there.
The uploaded file itself is never stored or logged; only those parsed rows are.

A count below **k = 10** never enters the database. Its row is kept with that
count empty and flagged as withheld, so coverage can say the cell exists while
its count is unknown, never zero. A database check refuses any stored count
below 10, whatever writes it. A file with a column that looks like a
person-level identifier (a card number, a user or member id, a name, an email
address or a phone number) is refused whole, since such a file is a transaction
log rather than an aggregate. A second row for a cell already read is refused
rather than summed, so two counts below 10 cannot add up past the threshold. The rule holds per cell: the import does not check whether two stored cells that overlap (two bands that overlap, or a stop-level row beside per-route rows at the same stop) differ by less than 10.
Deleting an import deletes all of its rows.

## CSV format

One header row, then one row per cell. Header names are matched without regard
to width or case.

| Column | Required | Content |
|---|---|---|
| `stop_id` or `stop_name` | one of them | The stop. A `stop_id` is matched after NFKC folding with its case kept, the feed's own spelling winning when several ids fold alike; a `stop_name` after NFKC folding and lowercasing, as every search box folds. A name that several stops share is refused, so give the `stop_id`. |
| `route` | no | A route code or route short name. Without one, the count is the stop's, whichever route serves it. |
| `day_type`, or `date_from` and `date_to` | one of them | `平日`, `土曜`, `日祝`, `土日祝` (or `weekday`, `saturday`, `sunday_holiday`, `weekend_holiday`). Dates instead of a day type must equal the import's period: the row then covers every day in it. |
| `band_start`, `band_end` | yes | `HH:MM` on the timetable's clock: after midnight is written `24:30`, as GTFS writes it. A band lies inside one service day, from 04:00 to 28:00. |
| `boardings` | yes | A whole number of people; `1,234` is read. |
| `alightings` | no | Same as `boardings`; blank means not counted. |

Stops and routes are matched against the operator's loaded timetable. The file is
read as UTF-8 (with or without a BOM) or CP932 (Windows Shift_JIS). A file over
`MAX_UPLOAD_BYTES` or `MAX_DATA_ROWS` is refused whole. A refused row is named by
its spreadsheet row number, the header being row 1. Any other column is not read,
and the preview names it.

## Preview, import and coverage

An upload is checked first. The preview stores nothing and reports the kept,
withheld and refused row counts, with the first refusals and their reasons. The
import step sends the same file again and stores its rows as one import.

Coverage reads one import against each route of the operator's loaded timetable.
A route's stops are the stops its trips call at. Each stop is in one of three
states: **counted** (some band there has a count), **count unknown** (it has
cells, but every count was below 10) or **no data**. The share covered is the
counted stops over all the route's stops. A route-less cell covers its stop for
every route serving it; a cell naming a route covers only that route.
