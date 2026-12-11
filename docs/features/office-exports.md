# Office files and 様式 presets

English | [日本語](office-exports.ja.md)

**Frozen.** Every file on this page stays in the code and keeps working, but nothing
new is built for them; [Audience and job](audience.md#frozen-features) says why.

The exports a council officer files: Excel workbooks for the council report,
the Routes table, the places-to-monitor list, an experiment (実証運行) and a
timetable revision (the 減便 tracker), and PowerPoint slides for the council
report. Each screen links its own file; this page holds what they share.

| Screen | Endpoint | Layout module |
|---|---|---|
| Council report | `GET /api/{agency_id}/reports/council_summary?format=xlsx\|pptx` | `council_layout.py` |
| Routes table | `GET /api/{agency_id}/reports/route_table?format=xlsx` | `route_table_layout.py` |
| Places to monitor | `GET /api/network/supply/monitoring?format=xlsx\|csv` | `monitoring_layout.py` |
| Experiment | `GET /api/experiments/{id}?format=xlsx` | `experiment_layout.py` |
| 減便 tracker | `GET /api/{agency_id}/timetable-revisions/diff?format=xlsx` | `revision_layout.py` |

## What every file holds

- Each file is read from its screen's own JSON response and reader, so the
  file and the screen state the same figures. None scans the ClickHouse
  `updates` table beyond what its screen already does (the Routes table under
  a time band, as on the screen).
- Every sheet opens with a header block: the document, the period or dates,
  the conditions, the method version, when it was made, and the data credit.
- A figure is a numeric cell. Unknown or withheld is an empty cell, never 0,
  and a withheld figure carries its reason in words beside it.
- The `definitions` sheet carries the `DefinitionMeta` stamp of the observed
  figures (one per operator in an experiment).
- Feed, operator and admin text is written inert (`api.office_files`): no
  cell becomes a formula, an external reference or a hyperlink.
- The file is Japanese unless `lang=en` asks for English; the screens pass
  their UI language.

The 減便 tracker's workbook covers every day type, as its CSV does: the
day-type totals, the changed stops, the new gaps under `from_hour`,
`to_hour` and `gap_min` (the new-gaps defaults when unset, which only
`format=xlsx` takes), and each day type's routes with their observed weeks.

## 様式 presets

A preset lays out a file's main table in its own columns: which fields, in
which order, under which Japanese and English headings, with an optional
number format. The Routes table, the places-to-monitor list and an
experiment's routes take one as `layout=<key>`; without it a file keeps its
own columns. A key that names no preset of that document is a 422.

- **Where.** One TOML file per preset in `pipeline/reports/formats/`, its
  file name the key. Presets are read from that directory alone; there is no
  upload.
- **Why TOML.** The standard library's `tomllib` reads it, so a preset needs
  no dependency and has no unsafe-load mode, and a council edits it as easily
  as YAML.
- **Checked at load.** Every file is read when the application starts, and
  every field is checked against its document's field registry (`FIELDS` in
  the layout module). An unknown field, an unknown key, a missing heading or
  a number format other than a count's (`0`, `0.0`, `#,##0`) stops the start
  and fails `tests/unit/test_office_presets.py`, never a request. A
  percentage is held as 0 to 100, so a `%` format is refused.
- **One path.** A file's own columns are a layout of the same registry
  (`DEFAULT_LAYOUT` in each module), written through
  `pipeline/reports/columns.py`, so a preset can only rearrange, rename and
  format what the default already states.
- **Shipped.** No official per-column 様式 is published for these lists, so
  the three presets are the app's own mappings, and each says so in its notes:

  | Key | Document | Title |
  |---|---|---|
  | `keikaku_hyoka` | routes | 地域公共交通計画 評価表（系統別の定時性） |
  | `kotsu_kuhaku_monitoring` | monitoring | 交通空白 要モニタリング地点一覧 |
  | `jissho_kekka` | experiment | 実証運行 結果表 |

A file laid out by a preset names it in the header block (様式 / Layout),
prints its notes under the table and ends its file name with the key. The
council report and the 減便 tracker take no preset: neither has one
column table a 様式 rearranges.

The format of a file:

```toml
document = "routes"            # routes, monitoring or experiment
title_ja = "..."
title_en = "..."
notes_ja = ["..."]             # optional
notes_en = ["..."]

[[columns]]                    # one per column, left to right
field = "on_time_pct"          # a key of the document's FIELDS
header_ja = "定時率（％）"
header_en = "On-time rate (%)"
number_format = "0.0"          # optional
```

A places-to-monitor preset's `compare_*` and `change` columns appear only
when the list is asked for with a comparison date.

## Slide template

The council deck is built on `pipeline/reports/templates/council.pptx`. The
asset sits beside the code that reads it, in the package the deployed image
ships; the image leaves out `docs/` but for `docs/features/`.
`scripts/build_council_template.py` writes it, and
`tests/unit/test_council_template.py` checks that the committed file is the
script's output part for part, so its content is reproducible and reviewable
as code.

- The deck uses two layouts by name: `Title Only` for the headline and the
  corridor slides, and `Title and Content` for the definitions, whose body
  placeholder (idx 1) holds them. Titles go into the layouts' title
  placeholders.
- The tiles, the corridor table and the footer are placed in code, scaled to
  the template's slide size. The footer, with the method version, the
  snapshot id and the data credit, is a text box on every slide, because a
  new slide takes no footer placeholder from its layout.
- `pipeline/reports/slide_geometry.py` holds the reference slide size, the
  margins, the title, body and footer offsets and the two layout names, which
  the script and the deck both read.
- The deck is restyled by editing the script (its master, layouts and title
  style) and rebuilding the file; the committed file must match the script.
