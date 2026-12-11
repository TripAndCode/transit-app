# アーキテクチャ

[English](architecture.md) | 日本語

リアルタイムの観測が事業者のフィードから画面上の数値になるまでの道筋と、その途中でどのストアが
それを持つかをまとめています。短い版は [README](../README.ja.md#概要) にあります。各数値の定義は
[算出方法](methodology.md)に、データの読み込みとデプロイの設定は[運用](operations.ja.md)に
あります。

## データの流れ

```text
GTFS-RT feeds
    |
    v
Oracle collector -- daily archives --> Cloudflare R2 (history)
    |
    | pushed polls
    v
ClickHouse updates_live (today) --cron: promote closed JST days--> updates (history)
    |                                                                  |
    |                                                    analyze --> Postgres agg_*
    v                                                                  |
FastAPI + React SPA  <-------------------------------------------------+
```

- API は通常、事前に計算した `agg_*` テーブルを読みます。時間帯を狭く絞った問い合わせは、
  ClickHouse を直接読むことがあります。
- Postgres には、集計、静的 GTFS（PostGIS）、アプリケーションのデータを置きます。FastAPI は
  API とビルド済みの SPA を同じオリジンから配信します。

主な入口：

- `gtfs_pipeline.py`：コマンドラインのパイプラインの入口。
- `pipeline/ingest.py`：GTFS-Realtime の解析。
- `pipeline/static_loader.py`：静的 GTFS の読み込み。
- `pipeline/analyze.py`：集計の作り直し。
- `api/main.py`：FastAPI アプリケーション。
- `frontend/src/`：React アプリケーション。

## ライブと履歴

- 本番のコレクターは Oracle です。ポーリングの結果を API へ送り、API はそれを `updates_live`
  に持ちます。コレクターは日次のアーカイブも R2 へアップロードします。
- 毎日の cron ポークが、締まった JST の日をそれぞれ `updates`（履歴）へ昇格させ、集計を
  作り直します。スタンドアロンのデプロイでは、ポーラーがこれを行います。後からその日の完全な
  アーカイブを読むアーカイブ取り込みは、送られてきたポーリングだけを持つこの昇格済みの写しを
  置き換えます。
- コレクターからのストリーミングがない場合、`ingest_live` はポークごとにライブのポーリングを
  1 回行います。
- 事業者の GTFS-RT 運行情報（Service Alerts、任意の `alerts_url`）は Postgres の
  `service_alerts` に入ります。スタンドアロンのポーラーからは 5 分ごと、cron ポークでは
  1 回ごと、手作業では `gtfs_pipeline.py ingest_alerts` で取り込みます。詳しくは
  [annotations.md](features/annotations.md#service-alerts)（英語）にあります。

各テーブルをどのコマンドが埋めるか、まだライブの写しのままの日をどうするかは、
[運用 ▸ データの読み込み](operations.ja.md#データの読み込み)にあります。

## 集計と有効な時刻表

`analyze` は、`pipeline/ch_aggregates.py` の `COPIED_TABLES` にあるテーブルを ClickHouse で計算して
そこに保存し、Postgres へ写します。全期間のテーブルは、遅延の件数と、各日に観測された停留所と
系統の組を持つ ClickHouse だけのテーブルから仕上げます。

各行は、その運行日に有効な時刻表（`pipeline/timetable_in_force.py`）と結び付けて読みます。
有効な時刻表とは、読み込んだ時刻表のうち、フィードの日付が（なければカレンダーが）その日を
含む最新のものです。

- 別の時刻表に対して、あるいはどの時刻表にも対さずに取り込まれた行は、下で述べるアーカイブから
  有効な時刻表の予定時刻と日種別を取ります。系統を取るのは、フィードが系統を示さなかった場合
  だけです。
- 記録されたどの時刻表もカバーしない日は、その行を取り込んだときの時刻表を保ちます。その
  バージョン名でアーカイブされたもの、名前がどれにも対応しないときは読み込み済みのものです。
- 静的な時刻表と結合する行は、同じ時刻表の停留所と結合します。

残りは `analyze` が Postgres で作ります。そのうち滞留と走行時間は、各停留所の訪問の予定時刻を
同じアーカイブから取り、到着と出発を組にする ClickHouse の走査を通します。これらのテーブルより
古い ClickHouse は、次の `analyze` の前にスキーマの適用（`make ch-bootstrap`。デプロイの
スキーマの手順でも適用されます）が必要です。

## 時刻表アーカイブ

事業者が読み込む時刻表は、すべて内容のハッシュのもとで ClickHouse に保存します。停留所の時刻は
`static_stop_times_archive` に、取り込みが付けるとおりの予定は `static_schedule_archive` に
入ります。`static_version_map` は各バージョン名がどの内容を持っていたかを、
`static_version_spans` は各名前がカバーする日を記録します。`load_static` は入ってくる時刻表の
期間を記録し、出ていく時刻表を置き換える前にアーカイブします。`analyze` は、読み込み済みの
時刻表の内容か期間が欠けているとき、それをアーカイブします。

- `scripts/backfill_timetable_archive.py` は、アーカイブが保存を始める前に読み込まれた名前の分を、
  保存してある zip から埋めます。`--headways` を付けると、現在の `agg_route_headway` の
  バージョンで保存されていないアーカイブ済みの時刻表の運行間隔を、同じ zip から記録し直します。
  古いバージョンで保存されていた場合も、一度も保存されていない場合も対象です。
- `static_calendar_archive` は各時刻表のカレンダーを、バージョン名と内容のもとで保存します
  （同じ名前でカレンダーだけを取り直した場合は、最初のカレンダーを保ちます）。`--calendars`
  は、カレンダーが保存されるようになる前にアーカイブされた時刻表の分を、同じ zip から保存します。
- これらのテーブルより古い ClickHouse は、次の `load_static` または `analyze` の前にスキーマの
  適用（`make ch-bootstrap`。デプロイのスキーマの手順でも適用されます）が必要です。

Postgres はこの対応を `static_version_contents` に写します。各名前を最新の内容で持ち、対応の
各行の直後に書くので、定義のスタンプは ClickHouse を読まずに各時刻表の内容を示せます。
`scripts/fill_version_contents.py` は、写しができる前に書かれた対応を写します。写しのない
Postgres は、次の `load_static` または `analyze` の前に `make migrate` が必要です。

## 付け替えた履歴

ある日に有効なバージョンの内容が、その日の行を取り込んだときのものと異なる場合、`analyze` は
そのバージョンのもとに付け替えたその日の行を `updates_filed`（`pipeline/refiled.py`）に書きます。
`analyze` 自身の読み取りとライブの走査は、`updates_filed_dates` がその日の付け替えを変わらない
ものとして示す間、アーカイブと結合する代わりにそこから行を取ります。`analyze` の作り直しの範囲の
外にある付け替えの日は、`scripts/write_refiled_history.py --apply` が書くまで有効な書き込みを
持ちません。そのため、付け替えの規則（`pipeline.refiled.RULES`）が変わったら、このスクリプトを
もう一度実行します。

## 計画便

各日の計画便は、その日を計画する時刻表が読み込まれている間に `planned_trips_daily` へ保存します。
`analyze` は実行のたびに、読み込み済みの時刻表がカバーする今日より前の日のうち、件数がまだ
保存されていない日をそれぞれ保存します。`load_static` は、入ってくる時刻表が始まる前に、出ていく
時刻表の日（今日以降の日も含む）をまず保存します。進行中の日は、その日が終わるまで、その日に
最後に読み込まれた時刻表に従います。運行率は、読み込み済みの時刻表より先に保存済みの日を読むので、
時刻表を読み込み直しても過去の日が運行率から抜けることはありません。最初の保存より前の日を
作り直す手段はありません。

停留所のイベントが便と並べて保存されるようになる前に保存された日は、
`scripts/fill_planned_stop_events.py` がその日に有効だったアーカイブ済みの時刻表から計算するまで、
停留所のイベントを不明のまま保ちます。計算するのは、その時刻表のカレンダーがアーカイブされて
いて、その計画便がその日の保存済みの件数と等しい場合だけです。

## 調査ノートと LLM

調査ノートは、カードから既製の分析を実行します。カードはツールと引数を指定するので、決定的な
SQL ツール（`pipeline.query.tools.dispatch`）へそのまま進み、モデルは関わりません。ログインした
読者のカードは `POST /api/{agency_id}/conversations/{cid}/messages` を通って調査に保存され、
ログインしていない読者のカードは `POST /api/{agency_id}/ask/card` を通って何も保存されません。

自由記述の質問は `POST /api/{agency_id}/ask` に送られます。まず固定のルールが答え、ルールで
答えられないものだけが LLM に届きます。LLM も同じ決定的なツールを通して答えます。保存した
カードへの追加質問（`POST /api/{agency_id}/conversations/{cid}/followup`）は、そのカードの結果
だけについて LLM に尋ね、ツールを再び実行することはありません。どちらの LLM の段階も、次の
すべてを満たすときだけ動きます。

- キルスイッチが許している（`ask_llm_enabled`、追加質問ではさらに `ask_followup_enabled`）。
- プロバイダーのキーが設定されている（`/api/config` は、キーと `ask_llm_enabled` の両方を
  `llm_enabled` としてまとめて報告します）。
- 呼び出し元が、管理者が承認したアカウントでログインしている。

リクエストの経路とファイル単位の詳細は、[調査ノートの手引き](features/ask-tab.md)（英語）に
あります。

## API

主なエンドポイントは次のとおりです。

| エンドポイント | 用途 |
| --- | --- |
| `GET /health` | 死活の確認 |
| `GET /health/ready` | 準備の確認：両方のデータベースが応答すれば 200、そうでなければ応答しない方を示して 503 |
| `GET /api/agencies` | 事業者の一覧 |
| `GET /api/{agency_id}/delays/live` | 最新のリアルタイムの遅延 |
| `GET /api/{agency_id}/reports/{type}` | レポートのデータまたは CSV。協議会レポートは `format=xlsx` か `pptx` でも、系統の表は `format=xlsx` でも出せます（凍結した機能）。[手引き](features/office-exports.md)（英語） |
| `GET /api/{agency_id}/delays/heatmap` | 遅延ヒートマップのデータ（API だけ。SPA は呼び出しません） |
| `POST /api/{agency_id}/conversations/{cid}/messages` | ログインした読者の調査ノートのカード。調査に保存します。決定的なツール |
| `POST /api/{agency_id}/ask/card` | ログインしていない読者の調査ノートのカード。何も保存しません |
| `POST /api/{agency_id}/ask` | 自由記述の質問：固定のルール、承認されたアカウントにはその後に LLM |
| `GET /api/auth/{provider}/login` | Google または GitHub の OAuth を始める |
| `/api/admin/board`, `/api/admin/runs` | 管理画面：全事業者の状態ボードと実行のタイムライン |
| `/api/admin/agencies*` | 管理画面の事業者一覧、事業者ごとの状態、診断のドロワー |
| `/api/admin/users*` | 管理画面のユーザー管理、セッション |
| `/api/admin/audit` | 管理操作とログインを合わせた監査ログ |
| `/api/admin/ops` | 読み取り専用の運用状態のスナップショット（マイグレーション、集計の鮮度） |
| `/api/admin/flags` | 機能フラグの登録簿：解決済みの値と DB の上書き |
| `/api/admin/snapshots*`, `GET /api/snapshots/{id}`, `GET /api/snapshots/{id}/today`, `GET /api/snapshots/{id}/export` | 固定したスナップショット：管理者が作成、一覧、削除します。リンクを知っていれば誰でも、1 件のスナップショット、その問い合わせの今日の数値、協議会レポートの Excel と PowerPoint のファイル（凍結した機能）を読めます。[手引き](features/snapshots.md)（英語） |
| `GET /api/places`, `GET /api/places/of-stop`, `GET /api/places/{place_id}` | 画面「停留所（全事業者）」：1 つの停留所を、そこを通るすべての事業者にわたって読みます。名前から、または事業者の停留所から引けます。[手引き](features/places.md)（英語） |
| `GET /api/corridors`, `GET /api/corridors/{id}`, `/api/admin/corridors*` | 画面「路線軸（全事業者）」：管理者が定めた停留所の連なりを、それに沿って走るすべての事業者にわたって読みます。[手引き](features/corridors.md)（英語） |
| `GET /api/experiments`, `GET /api/experiments/{id}`, `/api/admin/experiments*` | 画面「実証運行の評価」：管理者が定めた実証運行の対象系統と対照系統を、その前、最中、後で読みます（凍結した機能）。[手引き](features/experiments.md)（英語） |
| `/api/admin/ridership*` | 乗降データ：管理者がアップロードした、停留所と時間帯ごとの乗車人数の集計と、各系統のカバー率。10 未満の人数は保存しません（凍結した機能）。[手引き](features/ridership.md)（英語） |
| `GET /api/{agency_id}/annotations`, `/api/admin/annotations*` | 推移グラフの注記：祝日、時刻表のバージョン、大雨、フィードの欠け、ライブの観測だけの日を各情報源から読み、管理者のメモを加えます。[手引き](features/annotations.md)（英語） |
| `/api/admin/ask/*` | Ask の問い合わせログとファネル |
| `/api/admin/architecture/*` | 製品内のアーキテクチャのページに `docs/features/*.md` を配信 |

ほとんどのデータのエンドポイントは、`from`、`to`、`dow`、`time_band`、`service`、`routes` の
絞り込みを受け付けます。サーバーの実行中に `OPENAPI_DOCS_ENABLED` がオンなら、FastAPI の
`/docs` で API の文書を読めます（[機能のキルスイッチ](operations.ja.md#機能のキルスイッチ)）。

例：

```bash
# A signed-out call gets the rules-stage answer. An LLM-grounded answer needs
# the session cookie of a signed-in account that an admin approved for it.
curl -X POST http://localhost:8000/api/1/ask \
  -H 'Content-Type: application/json' \
  -H 'Origin: http://localhost:8000' \
  -H 'Cookie: sid=<your session cookie>' \
  -d '{"question":"系統5の遅延は？"}'
```
