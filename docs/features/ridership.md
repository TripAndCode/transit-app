# Ridership data

English | [日本語](ridership.ja.md)

**Frozen.** Ridership import stays in the code and keeps working, but nothing new is
built for it; [Audience and job](audience.md#frozen-features) says why.

Boardings and alightings per stop and time band, from IC-card extracts, a 乗降調査
(boarding survey) or an estimate. An admin uploads them as CSV on the **Ridership data**
page (`/admin/ridership`; [admin-control-room.md](admin-control-room.md#ridership-data)
lists its endpoints). The parser is `pipeline/ridership_import.py`, coverage is
`pipeline/ridership_coverage.py`, and the tables are `ridership_imports` and
`ridership_observations`.

## Privacy rules

Keep these when you change the import.

- **Aggregates only.** The import keeps counts per cell, never data about a person. The
  uploaded file is never stored or logged, only the parsed rows.
- **k = 10.** A count below 10 never enters the database. Its row is kept with the count
  empty and marked withheld, so it reads as unknown, never as zero. A database check
  refuses any stored count below 10.
- **An allow-list of columns.** A file with any column outside the list is refused whole.
  So an extract with a card number, a member id or a name cannot be imported.
- **No summing.** A second row for a cell already read is refused, so two counts below 10
  cannot add up past the threshold.
- **Per cell only.** The import does not check whether overlapping cells (two overlapping
  bands, or `weekend_holiday` beside `saturday`) differ by less than 10.
- An upload is previewed first, and the preview stores nothing. Deleting an import deletes
  all of its rows.
