# レポートタブ

[English](reports-tab.md) | 日本語

レポートは、データを持ち出すための画面です。印刷できる期間のまとめ、保存した分析、協議会向け報告と遅延の記録、時刻表の改正を扱います。

## 4つのビュー

レポートの URL は `/agencies/:agencyId/reports` です。`doc` パラメータでビューが決まり、見出しの下の切り替えから各ビューへ移れます。古い `view` パラメータと `/saved` は、ここへリダイレクトします（`frontend/src/routes/destinations.ts` の `savedTarget`）。

| `doc` | 切り替えのラベル | 内容 |
|---|---|---|
| なし | 期間のまとめ / Period summary | 印刷できる期間のまとめ（既定） |
| `saved` | 保存した分析 / Saved analyses | このブラウザに保存した分析 |
| `council` または `certificate` | 協議会向け報告・遅延の記録 / Council report & delay record | `council_summary` と `delay_certificate` |
| `revisions` | 時刻表の改正 / Timetable revisions | 改正を停留所ごとに比べる |

## 期間のまとめ

読者が印刷する画面です。書き出しメニュー（グラフの PNG、1つにまとめた CSV、「共有リンクを作成」、「印刷 / PDF として保存」）、スコープバー、期間のブロック、「確認したい路線」が並びます。

- 平均遅延と観測数は、概況の `headline` です。平均遅延は、`headline.reference` が成り立つときだけ過去90日と比べます。
- 定時率と5分超の遅れの割合は、路線の表の行を観測数で重みづけして合算します。agency 全体の値を返す応答がないためです。比較は付けず、`reliable_min_samples` に届く路線がなければ「—」と表示します。
- 根拠の文は、agency、期間、観測した日数を示します。曜日や時刻表で絞ったときは、除いた日と欠けた日を区別できないため、日数だけを示します。
- 「日別の平均遅延」のグラフの下で、7日移動平均を最も上回った日は、その日の時間帯別の推移へリンクします。
- 「確認したい路線」は、平均遅延の大きい10路線を、路線の表と同じ行（`route_table`、平均遅延順）で並べたものです。各行は同じスコープのまま路線のページへリンクします。

## 保存した分析

`?doc=saved` は、このブラウザに保存した分析を並べます（`savedAnalyses.ts`）。読み取りと削除だけで、追加はできません。項目は固定した結果ではなく絞り込み条件で、開くと今のデータを問い合わせます。スコープバーの下の「保存したビュー ▾」は別の機能です。

## 遅延の記録

`delay_certificate` は「遅延の記録（参考）」と表示します。事業者のリアルタイムフィードから作る参考文書で、事業者が発行する証明書ではありません。文面に「証明書」という語は使わず、カードに免責を載せます（`tests/frontend/i18n_glossary.test.mjs`）。型 ID、`doc=certificate`、API は古い名前のままです。日と路線がそのまま範囲なので、スコープバーはありません。

読者は、日（最新のデータ日まで）、路線、便（`GET /api/{agency_id}/delay_record/trips`）、乗車する停留所（`.../stops`）の順に選びます。規則は `pipeline/reports/delay_record.py` にあります。

- 選んだ停留所の発車遅延を示し、便はその停留所の発車予定時刻で呼びます。
- 便は時刻表ではなく観測から作ります。読み取りのない便は出さず、読み取りのない終点も出しません。
- 予定時刻は読み取りと一緒に保存した `scheduled_sec`、実際の時刻はそれに遅延を足したものです。24:00 を過ぎた時刻は「翌00:12」と読みます。読み取りの `scheduled_time` の時計は使いません。
- 停留所名は、読み込んだ時刻表がその日にその便を運行するときだけ、そこから取ります。それ以外は、照合できなかったと記録に書きます。
- 選んだ停留所に読み取りがなければ、値は出さず、前後の近い記録済みの停留所を示します。

「遅れた便の一覧」は、その日の全路線の遅れた発車を、便ごとに1行（最も早く記録された停留所）で並べ、CSV を付けます。

## 協議会向け報告

**凍結済み**で、印刷レイアウトとファイルも同じです（[対象と役割](audience.ja.md#凍結された機能)）。どこでも「協議会向け報告」と呼びます。`CouncilSummaryBlock.tsx` は、定時率、早発率、平均遅延、観測数、計画便数、運行実施率、他の事業者との比較を表示します。

- 計画便数と実施率は、時刻表が計画する日だけを数えます（`planned_trips_daily`、なければ読み込んだ時刻表。`pipeline/planned_trips.py`）。期間に足りないときは、`covered_days` と `window_days` から表示します。
- 実施率がないときは「—」と `delivered_missing` の理由を表示します。期間とその前の90日に運休を1件も送らないフィードは、運休を報告していないものとして扱い、100% とは表示しません。
- 比較可能性の判定は、同じ日付について agency 一覧が持つキャッシュ済みの行から取ります（[比較可能性の条件](network-tab.ja.md#比較可能性の判定)）。2つは食い違えません。判定は agency 全体・既定のプリセットのもので、絞り込みは定時の数値を変えても判定は変えません。一覧に agency がないときは `comparability` が null になり、タイル、脚注、CSV の列は空欄です。
- 数値の後に回廊を並べます（[corridors.ja.md](corridors.ja.md#協議会向け報告)）。管理者には、路線の評価も画面だけに表示します（[route-report-card.ja.md](route-report-card.ja.md#協議会レポートの系統ごとの評価)）。
- 管理者が印刷すると、先にスナップショットを作り、そのリンクをフッターに印刷します（[snapshots.ja.md](snapshots.ja.md#紙に印刷する)）。

## ExcelとPowerPoint

報告と同じく**凍結済み**です。すべての Office ファイルに共通する規則は [office-exports.ja.md](office-exports.ja.md) にあります。

- `GET /api/{agency_id}/reports/council_summary?format=xlsx|pptx` は、報告の通常のクエリを受け取り、書き出しメニューから使います。スナップショットのファイルは `GET /api/snapshots/{id}/export` から出ます（[snapshots.ja.md](snapshots.ja.md#officeファイル)）。どちらも同じコード（`pipeline/reports/council_layout.py`）を通ります。
- ブックのシートは、数式から参照できる固定の英数字名です。`summary`、`corridors`（古いスナップショットにはなし）、`definitions`、`comparability`。スライドは3枚で、`pipeline/reports/templates/council.pptx` に載せます。
- テキストのセルは最大4,000文字（`api/office_files.py`）、回廊の表は最大5,000行です。

## 印刷時のクレジット

agency のページを印刷すると、最後に元のオープンデータのクレジットが入ります（`PrintFrame.tsx` の `PrintCredit`）。紙ではリンクが使えないので、リンクの付いた名前のあとに URL を添えます。協議会向け報告と遅延の記録の CSV も、前書きの最後に同じクレジットを置きます。期間のまとめの CSV は、取り込む側のために形を変えないよう、クレジットを入れません。出典の一覧は `frontend/src/components/dataSources.json` だけで、SPA とサーバー（`pipeline/data_sources.py`）が読みます。

## コードの場所

- `frontend/src/tabs/SavedExportTab.tsx`（切り替え）と `ReportsHomeTab.tsx`。
- `frontend/src/components/analysis/DelayCertificateLookup.tsx` と `CouncilSummaryBlock.tsx`、`frontend/src/components/PrintFrame.tsx`。
- `pipeline/reports/council.py` と `delay_record.py`。
- `/api/{agency_id}/reports/` 配下の `trend`、`route_table?sort=avg`、`ranking`、`council_summary`、`delay_certificate`、および `/overview/summary`。標準では事前集計の `agg_*` を読み、時間帯など絞り込みが必要なときは ClickHouse を直接走査します。

## 確認方法

フロントエンドは `ReportsHomeTab.test.tsx` と `SavedExportTab.test.tsx`、バックエンドは `tests/api/test_reports.py` です。手で確かめるときは、自分の DB を使います（`AGENTS.md` の「Hard rules」）。
