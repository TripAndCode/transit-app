# Ridership data

English | [日本語](ridership.ja.md)

**Frozen.** Ridership import stays in the code and keeps working, but nothing new is
built for it; [Audience and job](audience.md#frozen-features) says why.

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
`ridership_observations`, one per cell: the stop (the timetable poles it stands
for, and the stop as the file wrote it), optionally a route, a day type or the
whole period, a time band, and the boardings and alightings counted there. The
uploaded file itself is never stored or logged; only those parsed rows are. What
goes back to the admin who uploaded it is the names of the headers a refused file
was refused for (the columns it does not read), and, for each refused row, the
value of the cell at fault.

A count below **k = 10** never enters the database. Its row is kept with that
count empty and flagged as withheld, so coverage can say the cell exists while
its count is unknown, never zero. A database check refuses any stored count
below 10, whatever writes it.

Only the columns below are read. A file with any other column is refused whole,
naming those columns, so an extract that carries a card number, a member id, a
name or anything else about a person cannot be imported until those columns are
deleted. The check is an allow-list rather than a list of identifier patterns:
no list of the ways a spreadsheet names a person or a card is ever complete. An
empty header cell (a trailing comma) is no column, but a value under one refuses
the file too, naming the column by its position (`#6`).

A second row for a cell already read is refused rather than summed, so two
counts below 10 cannot add up past the threshold. The rule holds per cell: the
import does not check whether two stored cells that overlap (two bands that
overlap, a stop-level row beside per-route rows at the same stop, a 停留所
cell beside one of its poles, `weekend_holiday` beside `saturday` and
`sunday_holiday`, or a whole-period row beside day-typed rows) differ by less
than 10. Deleting an import deletes all of its rows.

## CSV format

One header row, then one row per cell. Header names are matched without regard
to width or case, in English or in the Japanese a spreadsheet writes. These are
the only columns a file may have; each may appear once.

| Column | Japanese headers | Required | Content |
|---|---|---|---|
| `stop_id` or `stop_name` | 停留所ID, 停留所コード / 停留所名, 停留所 | one of them | The stop; see below. |
| `route` | 系統, 系統名, 路線 | no | A route code, short name or long name; a name several routes share is refused. Without one, the count is the stop's, whichever route serves it. A route that calls at none of the stop's poles is refused. |
| `day_type`, or `date_from` and `date_to` | 日種別, 曜日, 曜日区分 / 開始日, 終了日 | one of them | `平日`, `土曜`, `日祝`, `土日祝` (or `weekday`, `saturday`, `sunday_holiday`, `weekend_holiday`). Dates instead of a day type must equal the import's period: the row then covers every day in it. |
| `band_start`, `band_end` | 開始, 開始時刻 / 終了, 終了時刻 | yes | `HH:MM` (or `HH:MM:00`) on the timetable's clock: after midnight is written `24:30`, as GTFS writes it. A band lies inside one service day, from 04:00 to 28:00. |
| `boardings` | 乗車人数, 乗車人員, 乗車数, 乗車 | yes | A whole number of people; `1,234` is read. |
| `alightings` | 降車人数, 降車人員, 降車数, 降車 | no | Same as `boardings`; blank means not counted. |

Stops are matched against the poles some trip of the operator's loaded timetable
calls at:

- A `stop_id` is matched after NFKC folding with its case kept, the feed's own
  spelling winning when several ids fold alike. An id no trip calls at (a parent
  station, an unused pole) is refused, pointing to the stop name.
- A `stop_name` is matched after NFKC folding and lowercasing, as every search
  box folds. A name several poles share stands for their 停留所 when
  `stop_clusters` puts every one of them in one group (same name, close
  together); the cell then keeps every pole of that group. A name whose poles
  lie in more than one group is refused, so give the `stop_id`.

The file is read as UTF-8 (with or without a BOM) or CP932 (Windows Shift_JIS). A
file over `MAX_UPLOAD_BYTES` or `MAX_DATA_ROWS` is refused whole, and so is a
period that runs backwards or spans more than 366 days. A refused row is named by
its spreadsheet row number, the header being row 1.

## Preview, import and coverage

An upload is checked first. The preview stores nothing and reports the kept,
withheld and refused row counts, with the first refusals and their reasons. The
import step sends the same file again and stores its rows as one import.

Coverage reads one import against each route of the operator's loaded timetable.
A route's stops are the poles its trips call at. A cell covers each of its poles
for every route that calls there, or only for the route it names. Each stop is in
one of three states: **counted** (some band there has a count), **count unknown**
(cells cover it, but every count was below 10) or **no data**. The share covered
is the counted stops over all the route's stops.
