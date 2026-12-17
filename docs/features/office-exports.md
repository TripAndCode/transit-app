# Office files and 様式 presets

English | [日本語](office-exports.ja.md)

**Frozen.** Every file on this page stays in the code and keeps working, but nothing
new is built for them; [Audience and job](audience.md#frozen-features) says why.

The Excel and PowerPoint files a council officer files, and the 様式 presets that rearrange their columns. Read
this before you change one of these exports or add a preset.

| Screen | Endpoint | Layout module |
|---|---|---|
| Council report | `GET /api/{agency_id}/reports/council_summary?format=xlsx\|pptx` | `council_layout.py` |
| Routes table | `GET /api/{agency_id}/reports/route_table?format=xlsx` | `route_table_layout.py` |
| Places to monitor | `GET /api/network/supply/monitoring?format=xlsx\|csv` | `monitoring_layout.py` |
| Experiment | `GET /api/experiments/{id}?format=xlsx` | `experiment_layout.py` |
| 減便 tracker | `GET /api/{agency_id}/timetable-revisions/diff?format=xlsx` | `revision_layout.py` |

## What every file holds

- Each file is built from its screen's own JSON response, so the file and the screen state the same figures. No
  export scans the ClickHouse `updates` table further than its screen does.
- Every sheet opens with a header block: the document, the period, the conditions, the method version, when it
  was made, and the data credit.
- A figure is a numeric cell. Unknown or withheld is an empty cell, never 0. A withheld figure has its reason in
  words beside it.
- The `definitions` sheet carries the `DefinitionMeta` stamp, one per operator in an experiment.
- Feed, operator and admin text is written inert by `api/office_files.py`. No cell becomes a formula, an external
  reference or a hyperlink.
- A file is in Japanese unless `lang=en` asks for English. The screens pass their UI language.

The 減便 tracker's workbook covers every day type, as its CSV does: the day-type totals, the changed stops, the
new gaps under `from_hour`, `to_hour` and `gap_min` (the new-gaps defaults when unset; only `format=xlsx` takes
them), and each day type's routes with their observed weeks.

## 様式 presets

A preset lays out a file's main table: which fields, in which order, under which Japanese and English headings,
with an optional number format. The Routes table, the places-to-monitor list and an experiment's routes take one
as `layout=<key>`. Without it, a file keeps its own columns. A key that names no preset of that document is a 422.

- Each preset is one TOML file in `pipeline/reports/formats/`, and the file name is the key. Presets are read from
  that directory only; there is no upload. The package docstring shows the file format.
- Every preset is checked at import against its document's field registry (`FIELDS`). An unknown field or key, a
  missing heading or a bad number format stops the app from starting and fails `tests/unit/test_office_presets.py`.
  It never fails a request.
- A number format is `0` or `#,##0`, with up to four decimals (`NUMBER_FORMAT` in `pipeline/reports/columns.py`).
  A `%` format is refused, because percentages are stored as 0 to 100.
- A file's own columns are a layout of the same registry (`DEFAULT_LAYOUT`), written through the same code. A
  preset can only rearrange, rename and format what the default already states.

No official per-column 様式 is published for these lists. The three shipped presets are the app's own mappings,
and each says so in its notes.

| Key | Document | Title |
|---|---|---|
| `keikaku_hyoka` | routes | 地域公共交通計画 評価表（系統別の定時性） |
| `kotsu_kuhaku_monitoring` | monitoring | 交通空白 要モニタリング地点一覧 |
| `jissho_kekka` | experiment | 実証運行 結果表 |

A file laid out by a preset names it in the header block (様式 / Layout), prints its notes under the table and
ends its file name with the key. A places-to-monitor preset's `compare_*` and `change` columns appear only when the
list has a comparison date. The council report and the 減便 tracker take no preset, because neither has a single
column table to rearrange.

## Slide template

The council deck is built on `pipeline/reports/templates/council.pptx`.

- The template sits beside the code that reads it, because the deployed image leaves out `docs/` except
  `docs/features/`.
- `scripts/build_council_template.py` writes it. `tests/unit/test_council_template.py` checks that the committed
  file matches the script's output part for part. To restyle the deck, edit the script and rebuild the file.
- `pipeline/reports/slide_geometry.py` holds the two layout names, the slide size and the offsets. Both the script
  and the deck builder read it.
- The footer is a text box on every slide, because a new slide takes no footer placeholder from its layout.

## Where the code lives

- `api/office_files.py`: workbook and slide writing, inert text, and the `layout` lookup.
- `pipeline/reports/columns.py`: columns, layouts and the allowed number formats.
- `pipeline/reports/formats/`: the presets and their loader.
