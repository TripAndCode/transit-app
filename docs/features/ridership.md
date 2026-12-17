# Ridership data

English | [日本語](ridership.ja.md)

**Frozen.** Ridership import stays in the code and keeps working, but nothing new is
built for it; [Audience and job](audience.md#frozen-features) says why.

Boardings and alightings per stop and time band, from IC-card extracts, a 乗降調査 (boarding survey) or an
estimate. An admin uploads them as CSV on the **Ridership data** page (`/admin/ridership`;
[admin-control-room.md](admin-control-room.md#ridership-data) lists its endpoints). Read this before you change
the import, mainly for its privacy rules.

## What is stored, and the k rule

- **Aggregates only.** The import keeps counts per cell, never data about a person. The uploaded file is never
  stored or logged; only the parsed rows are. `ridership_imports` keeps each import's provenance, and
  `ridership_observations` keeps one row per cell.
- **Little goes back.** The uploader sees only the refused headers (or a nameless column's position) and, for
  each refused row, the faulty cell's value. Neither reaches a log or the audit row.
- **k = 10.** A count below 10 never enters the database. Its row is kept with the count empty and marked
  withheld, so it reads as unknown, never as zero. A database check refuses any stored count below 10, whoever
  writes it.
- **An allow-list of columns.** A file with any column outside the table below is refused whole, naming the
  column. So an extract with a card number, a member id or a name cannot be imported until those columns are
  deleted. An allow-list, because no list of the ways a spreadsheet names a person is ever complete. A value
  under an empty header cell refuses the file too, naming the column by position (`#6`).
- **No summing.** A second row for a cell already read is refused, so two counts below 10 cannot add up past the
  threshold.
- **Per cell only.** The import does not check whether overlapping cells differ by less than 10. Examples are two
  overlapping bands, a stop-level row beside per-route rows, or `weekend_holiday` beside `saturday`.
- Deleting an import deletes all of its rows.

## CSV format

One header row, then one row per cell. Headers match in English or Japanese, ignoring width and case, and each
may appear once.

| Column | Japanese headers | Required | Content |
|---|---|---|---|
| `stop_id` or `stop_name` | 停留所ID, 停留所コード / 停留所名, 停留所 | one of them | The stop; see below. |
| `route` | 系統, 系統名, 路線 | no | A route code or name. Without it, the count is the stop's, whatever route serves it. |
| `day_type`, or `date_from` and `date_to` | 日種別, 曜日, 曜日区分 / 開始日, 終了日 | one of them | `平日`, `土曜`, `日祝`, `土日祝`, or `weekday`, `saturday`, `sunday_holiday`, `weekend_holiday`. Dates must equal the import's period. |
| `band_start`, `band_end` | 開始, 開始時刻 / 終了, 終了時刻 | yes | `HH:MM` on the timetable's clock, so after midnight is `24:30`. A band lies within one service day, 04:00 to 28:00. |
| `boardings` | 乗車人数, 乗車人員, 乗車数, 乗車 | yes | A whole number; `1,234` is read. |
| `alightings` | 降車人数, 降車人員, 降車数, 降車 | no | As `boardings`; blank means not counted. |

- A stop must be a pole that some trip of the operator's loaded timetable calls at.
- A `stop_name` that several poles share stands for their 停留所 only when `stop_clusters` puts all of them in
  one group. Otherwise it is refused; give the `stop_id`.
- A route name several routes share is refused, and so is a route that calls at none of the stop's poles.
- The file may be UTF-8, with or without a BOM, or CP932. A file over `MAX_UPLOAD_BYTES` or `MAX_DATA_ROWS` is
  refused, and so is a period that runs backwards or spans more than 366 days.
- A refused row is named by its spreadsheet row number, the header being row 1.

## Preview, import and coverage

An upload is checked first. The preview stores nothing, and shows the kept, withheld and refused counts with the
first refusals. The import sends the same file again and stores it as one import.

Coverage reads one import against each route of the loaded timetable. Each of a route's stops is in one of three
states, shown as **With a count**, **Count unknown (below 10)** or **No data**. The share covered is the stops
with a count over all of the route's stops. `pipeline/ridership_import.py` is the parser, and
`pipeline/ridership_coverage.py` computes coverage.
