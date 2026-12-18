# Office files and 様式 presets

English | [日本語](office-exports.ja.md)

**Frozen.** Every file on this page stays in the code and keeps working, but nothing
new is built for them; [Audience and job](audience.md#frozen-features) says why.

The Excel and PowerPoint files a council officer files, and the 様式 presets that
rearrange their columns.

| Screen | Endpoint | Layout module |
|---|---|---|
| Council report | `GET /api/{agency_id}/reports/council_summary?format=xlsx\|pptx` | `council_layout.py` |
| Routes table | `GET /api/{agency_id}/reports/route_table?format=xlsx` | `route_table_layout.py` |
| Places to monitor | `GET /api/network/supply/monitoring?format=xlsx\|csv` | `monitoring_layout.py` |
| Experiment | `GET /api/experiments/{id}?format=xlsx` | `experiment_layout.py` |
| 減便 tracker | `GET /api/{agency_id}/timetable-revisions/diff?format=xlsx` | `revision_layout.py` |

The writers are in `api/office_files.py`, and the layouts are in `pipeline/reports/`.

- Each file is built from its screen's own JSON response, so file and screen state the
  same figures.
- A figure is a numeric cell. Unknown or withheld is an empty cell, never 0.
- Feed, operator and admin text is written inert: no cell becomes a formula, an external
  reference or a hyperlink.
- The council deck uses `pipeline/reports/templates/council.pptx`. To restyle it, edit
  `scripts/build_council_template.py` and rebuild the file.

## 様式 presets

A preset rearranges, renames and formats a file's main table. The Routes table, the
places-to-monitor list and an experiment's routes take one as `layout=<key>`.

- Each preset is one TOML file in `pipeline/reports/formats/`, and the file name is the
  key. There is no upload.
- A bad preset stops the app from starting and fails `tests/unit/test_office_presets.py`.
  It never fails a request.
- A `%` number format is refused, because percentages are stored as 0 to 100.
- No official per-column 様式 is published for these lists. The three shipped presets
  (`keikaku_hyoka`, `kotsu_kuhaku_monitoring`, `jissho_kekka`) are the app's own mappings.
