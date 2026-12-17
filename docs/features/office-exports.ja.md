# Officeファイルと様式プリセット

[English](office-exports.md) | 日本語

**凍結中。** このページのファイルはすべてコードに残り、今も動きます。ただし新しい開発はしません。理由は[利用者と役割](audience.ja.md#凍結された機能)にあります。

協議会の担当者が提出に使う Excel と PowerPoint のファイルと、その列を並べ替える様式プリセットです。

| 画面 | エンドポイント | レイアウトモジュール |
|---|---|---|
| 協議会レポート | `GET /api/{agency_id}/reports/council_summary?format=xlsx\|pptx` | `council_layout.py` |
| 路線一覧 | `GET /api/{agency_id}/reports/route_table?format=xlsx` | `route_table_layout.py` |
| 要モニタリング地点 | `GET /api/network/supply/monitoring?format=xlsx\|csv` | `monitoring_layout.py` |
| 実証運行 | `GET /api/experiments/{id}?format=xlsx` | `experiment_layout.py` |
| 減便トラッカー | `GET /api/{agency_id}/timetable-revisions/diff?format=xlsx` | `revision_layout.py` |

書き出しは `api/office_files.py`、レイアウトは `pipeline/reports/` にあります。

- ファイルは、その画面自身の JSON レスポンスから作ります。ファイルと画面は同じ数値を示します。
- 数値は数値のセルです。不明または非公開は空のセルで、0 にはしません。
- フィード、事業者、管理者の文字列は、無害な文字列として書きます。数式、外部参照、ハイパーリンクになるセルはありません。
- 協議会のスライドは `pipeline/reports/templates/council.pptx` を使います。見た目を変えるときは、`scripts/build_council_template.py` を編集してファイルを作り直します。

## 様式プリセット

プリセットは、ファイルの主な表の列を並べ替え、名前を付け替え、書式を整えます。路線一覧、要モニタリング地点の一覧、実証運行の系統が、`layout=<キー>` で 1 つ指定できます。

- プリセットは `pipeline/reports/formats/` の TOML ファイル 1 つで、ファイル名がキーです。アップロードはできません。
- 不正なプリセットは、アプリの起動を止め、`tests/unit/test_office_presets.py` を失敗させます。リクエストが失敗することはありません。
- 割合は 0〜100 で保存しているので、`%` の数値書式は拒みます。
- これらの一覧には、列まで決めた公式の様式がありません。同梱の 3 つのプリセット（`keikaku_hyoka`、`kotsu_kuhaku_monitoring`、`jissho_kekka`）は、アプリ独自の対応づけです。
