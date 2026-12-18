# アーキテクチャ

[English](architecture.md) | 日本語

観測がフィードから画面上の数値になるまでの道筋と、各部分をそう作った理由です。短い版は
[README](../README.ja.md#仕組み) に、各数値の定義は[算出方法](methodology.md)に、データの
読み込みと設定は[運用](operations.ja.md)にあります。

## データの流れ

```text
GTFS-RT feeds
    |                       \
    v                        v
poller                   Oracle collector (optional)
    |                        |
    v                        v
ClickHouse updates_live  Cloudflare R2
    |                        |
    | day closes: promote    | archive ingest
    v                        v
ClickHouse updates <---------+
    |
    | analyze
    v
Postgres agg_*  ----->  FastAPI + React SPA
```

- **ライブ。** ポーラーが取得ごとに `updates_live` へ書き、今日の画面はそれを読みます。収集器を
  動かしている場合は、収集器が API を通して取得を送ります。
- **履歴。** 日本時間で運行日が締まると、昇格がその日を `updates` へ写し、`analyze` が集計を
  作り直します。昇格した日はライブで届いた取得しか持たないので、あとで R2 からその日の完全な
  アーカイブを取り込むと置き換わります。
- **読み出し。** レポートは前もって計算した `agg_*` を読みます。時間帯のように集計で扱えない
  絞り込みは、代わりに `updates` を走査します。1つの FastAPI のプロセスが API とビルド済みの
  SPA を配信します。
- **運行情報**（事業者の任意の `alerts_url`）は Postgres の `service_alerts` に入ります
  （[注記](features/annotations.ja.md#サービスアラート)）。

どのコマンドがどのテーブルを埋めるかは[運用 ▸ データの読み込み](operations.ja.md#データの読み込み)にあります。

## 設計判断

### 生の観測は ClickHouse に、数値は Postgres に

ClickHouse は生の報告と時刻表のアーカイブを持ちます。Postgres はリクエストが読むものを持ちます。
集計、PostGIS に入れた時刻表、アカウントや保存した調査、フラグ、監査ログといったアプリ自身の
データです。

- **理由。** 生のテーブルは増える一方で数億行に達し、集計はそのうち数列ずつを読むので、列指向の
  ストアが向いています。リクエストが求める索引を使う小さな読み出し、空間の問い合わせ、
  トランザクションは Postgres が得意です。一部の集計は ClickHouse で計算して写すので
  （`pipeline/ch_aggregates.py`）、API が読むのは1つのストアです。
- **代わりに払うもの。** 動かすストアが2つになります。ClickHouse にはマイグレーションの連なりが
  なく、スキーマは `CREATE … IF NOT EXISTS` の集まり（`db/clickhouse/schema.sql`）です。新しい
  テーブルは、それを使う実行の前に当てはめます。

### 変わったところだけを作り直す analyze と、定義が変わったときの全体の作り直し

- **時間の窓ではなく台帳。** `agg_feed_health` は各運行日が作成時に何行あったかを記録し、次の
  実行は数が動いた日を作り直します。停止のあとにたまった分を取り込むと何週間も前の日に行が入り、
  「直近 N 日」の窓ではそれを見逃します。
- **テーブルごとの指紋。** `agg_table_state` は、各テーブルのロジックの版、除外の範囲、事業者の
  取り込み方式、必要なら時刻表の内容を持ちます。どれかが変われば、そのテーブルとそこから作る
  テーブルをすべて作り直すので、リリースのあとに作り直しを覚えておく必要はありません。
- **1つのトランザクション。** 1回の実行はすべてのテーブルをまとめてコミットするので、途中で
  落ちても前の状態が残り、再実行しても安全です。
- **代わりに払うもの。** 行が同じ数だけ入れ替わった日は、変わっていないように見えます。これを
  作り直せるのは `make analyze-all FULL=1` だけです。

### 各日を、その日の時刻表で判断する

事業者は時刻表を差し替えます。過去の日をいまの時刻表で判断すると、別の便と照らしてしまいます。
そのため、各報告はその運行日に有効な時刻表と結びつけます（`pipeline/timetable_in_force.py`）。

- **すべての時刻表のアーカイブ。** 事業者が読み込んだ時刻表は、内容ハッシュと対象の日とともに
  ClickHouse に保存します。
- **付け替えた行。** ある日に有効な時刻表が、その日の行を取り込んだときと違えば、`analyze` が
  その行を正しい時刻表のもとに付け替えます（`pipeline/refiled.py`）。
- **計画便の保存。** 各日の計画便は、その日の時刻表が読み込まれている間に保存します
  （`pipeline/planned_trips.py`）。新しい時刻表を読み込んでも、運行率から過去の日は落ちません。
- **代わりに払うもの。** アーカイブが持つのは保存を始めたあとに読み込んだ時刻表だけで、最初の
  保存より前の計画便は残っていません。記録したどの時刻表も含まない日が必要な数値は、その日を除き、
  除いた日数を示します。[運用 ▸ 時刻表アーカイブの保守](operations.ja.md#時刻表アーカイブの保守)が
  アーカイブを欠けなく保ちます。

### 停留所の発着ごとに報告を1つ、除外のあとで

停留所の発着（1つの便の、1つの停留所での、1つの運行日の発着）は何度も取得され、取得のたびに
数えると便の重みが取得の回数で変わります。そのため、各発着は最新の報告だけを残します
（`pipeline/agg_sql.py` の、取得時刻についての `argMax`）。その前に、120分を超えて早い、または
遅い報告を、止まったか古いフィードのものとして捨てます（`MAX_PLAUSIBLE_DELAY_SEC`）。

- **代わりに払うもの。** 最新の報告もフィードの予測で、観測した発車ではありません。どの数値にも
  そう添えます。算出方法の[値の根拠](methodology.md#値の根拠と検証の状況)を見てください。

### LLM が選ぶのはツールで、数値ではない

調査ノートのカードはツールと引数を指定するので、モデルなしで決定的な SQL ツールを実行します。
自由記述の質問はまず固定のルールに回ります（`pipeline/query/router.py`）。ルールで答えられない
ものだけが LLM に届き、LLM の仕事は同じツールの1つを選ぶか断ることです
（`pipeline/query/chat.py`）。保存したカードへの追加質問はその結果だけについて LLM に尋ね、結果に
ない数値を挙げた答えは差し替えます（`pipeline/query/hallucination_guard.py`）。

- **理由。** アプリが示す数値は再現できなければならず、ツールは毎回同じ答えを返します。
- **条件。** LLM が動くのは、キルスイッチが許し、プロバイダーのキーがあり、管理者が承認した
  アカウントでログインしているときだけです。リクエストの経路は[調査ノートの手引き](features/ask-tab.ja.md)
  にあります。

### フラグ、監査、実行の記録

アプリは1人で運用するので、自分が何をしたかを記録し、デプロイなしで機能を止められるように
しています。

- **フラグ。** どのキルスイッチも、読む道は `pipeline/flags.py` の1つだけです。管理者の上書きが
  環境変数の既定に勝ち、読み出しは30秒キャッシュします。フラグの一覧は
  [運用](operations.ja.md#機能のキルスイッチ)にあります。
- **記録。** 管理者のすべての変更は変更前後の値とともに `admin_audit` に、すべてのパイプラインの
  ジョブは `pipeline_runs` に残ります。記録に失敗しても、変更やジョブは止まりません。

## API

`OPENAPI_DOCS_ENABLED` がオンの間は、FastAPI が `/docs` ですべてのエンドポイントを示します。
まず見るものは次のとおりです。

| エンドポイント | 用途 |
| --- | --- |
| `GET /health/ready` | 両方のデータベースが応答すれば 200、そうでなければ応答しない方を示して 503 |
| `GET /api/agencies` | 事業者の一覧 |
| `GET /api/{agency_id}/delays/live` | 最新のリアルタイムの遅延 |
| `GET /api/{agency_id}/reports/{type}` | レポートのデータ、または CSV |
| `POST /api/{agency_id}/ask` | 自由記述の質問：固定のルール、承認されたアカウントにはその後に LLM |

ほとんどのデータのエンドポイントは `from`、`to`、`dow`、`time_band`、`service`、`routes` の
絞り込みを受け付けます。管理用のエンドポイントは `/api/admin/` の下にあり
（[管理コントロールルーム](features/admin-control-room.ja.md)）、ほかは各機能の手引きにあります。

## コードの場所

| パス | 役割 |
| --- | --- |
| `gtfs_pipeline.py` | すべてのパイプラインのジョブのコマンドラインの入口 |
| `pipeline/ingest.py` | GTFS-Realtime の取得結果を行に変える |
| `pipeline/static_loader.py`, `pipeline/static_archive.py` | 静的 GTFS の時刻表を読み込み、それぞれを内容ハッシュで保存する |
| `pipeline/analyze.py` | 集計の作り直しを計画し、実行する |
| `pipeline/ch_aggregates.py` | ClickHouse で計算して Postgres へ写す集計 |
| `pipeline/agg_sql.py` | 集計の SQL。重複の排除と除外を含む |
| `pipeline/timetable_in_force.py`, `pipeline/refiled.py` | 運行日ごとに有効な時刻表と、付け替えた行 |
| `pipeline/query/` | 調査ノートのルール、ツール、LLM の段階 |
| `pipeline/flags.py`, `pipeline/runs.py`, `api/admin_audit.py` | キルスイッチ、実行の記録、管理者の監査 |
| `db/clickhouse/schema.sql`, `db/migrations/` | ClickHouse のスキーマと Postgres のマイグレーション |
| `api/main.py` | FastAPI アプリケーション |
| `frontend/src/` | React アプリケーション |
| `oracle_cloud/` | 任意の収集器：アーカイブの取得、R2 への同期、ヘルスチェック |
| `deploy/` | standalone の crontab と、ML レプリカの構成 |
| `tests/fixtures/synthetic_gtfs.py` | 手計算した結果と照らす、エンドツーエンドテスト用の合成フィード |
