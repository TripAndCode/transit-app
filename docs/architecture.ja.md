# アーキテクチャ

[English](architecture.md) | 日本語

リアルタイムの観測が事業者のフィードから画面上の数値になるまでの道筋と、その途中でどのストアが
それを持つかをまとめています。短い版は [README](../README.ja.md#仕組み) にあります。各数値の定義は
[算出方法](methodology.md)に、データの読み込みとデプロイの設定は[運用](operations.ja.md)に
あります。

要点はこうです。常時動くコレクターがすべてのフィードを取得し、取得ごとにアプリへ送り、日ごとの
アーカイブを Cloudflare R2 に保存します。生の観測は ClickHouse に入ります。毎日の `analyze` が
それを Postgres の集計に変え、FastAPI がその集計とビルド済みの React アプリを同じオリジンから
配信します。各部分をなぜそう作ったか、その代わりに何を払っているかは、下の
[設計判断](#設計判断)にあります。

## データの流れ

```text
GTFS-RT feeds
    |
    v
Oracle collector ---------- daily archives ---------> Cloudflare R2
    |                                                     |
    | polls, via the API                                  | archive ingest
    v                                                     v
ClickHouse updates_live ---- promote closed days ---> ClickHouse updates
    |                                                     |
    | live and today                                      | analyze
    v                                                     v
FastAPI + React SPA <--------- aggregates ----------- Postgres agg_*
```

- レポートは前もって計算した `agg_*` テーブルを読みます。時間帯のように集計表が当てはめられない
  絞り込みは、代わりに ClickHouse の `updates` を走査します。
- 1つの FastAPI のプロセスが、API とビルド済みの SPA を同じオリジンから配信します。

## 設計判断

### 生の観測は ClickHouse に、数値は Postgres に

ClickHouse は生の報告（`updates`、`updates_live`）と時刻表のアーカイブを持ちます。Postgres は
リクエストが読むものを持ちます。集計、PostGIS に入れた静的 GTFS、アカウント、セッション、保存
した調査、フラグ、監査ログといったアプリ自身のデータです。

- **理由。** 生のテーブルは増える一方で、数億行に達します。集計はそのうち数列ずつを読みます。
  月ごとに分け、事業者と取得時刻の順に並べた列指向のストアが、これに向いています。リクエストが
  求めるのは、索引を使う小さな読み出し、空間の問い合わせ、トランザクションです。これは Postgres
  が得意とすることです。
- **リクエストが読むのは1つのストア。** 一部の集計は、行のある ClickHouse の中で計算し、
  Postgres の同じ名前のテーブルへ写します（`pipeline/ch_aggregates.py` の `COPIED_TABLES`）。
  どちらの場合も、API は Postgres を読みます。
- **代わりに払うもの。** 動かすストアが2つになります。ClickHouse にはマイグレーションの連なりが
  ありません。スキーマは `CREATE … IF NOT EXISTS` の文の集まり（`db/clickhouse/schema.sql`）で、
  `make ch-bootstrap` かデプロイのスキーマ手順が当てはめます。ClickHouse の新しいテーブルは、
  それを必要とする次の実行の前に当てはめておく必要があります。

### 変わったところだけを作り直す analyze と、定義が変わったときの全体の作り直し

`analyze` は変わったところだけを作り直します（`pipeline/analyze.py`）。

- **時間の窓ではなく台帳。** `agg_feed_health` は、各運行日が作成時に何行あったかを記録します。
  次の実行はその数を ClickHouse の数と比べ、動いた日だけを作り直します。いつではなく何が変わった
  かを問うのは、コレクターの停止のあとにたまった分を取り込むと、何週間も前の日に行が入るため
  です。「直近 N 日」の窓では、それを見逃します。
- **テーブルごとの指紋。** `agg_table_state` は各テーブルの指紋を持ちます。ロジックの版、妥当な
  範囲による除外、事業者の取り込み方式、そして読み込み中の時刻表から作るテーブルではその時刻表の
  内容です。どれかが変われば、そのテーブルとそこから作るテーブルを、次の実行ですべて作り直します。
  リリースのあとに作り直しを覚えておく必要はありません。
- **1つのトランザクション。** 1回の実行は、すべてのテーブルをまとめてコミットします。再実行しても
  結果は同じで、途中で落ちれば前の状態に戻ります。
- **代わりに払うもの。** 台帳は行の数を比べます。そのため、行が同じ数だけ入れ替わった日は、
  変わっていないように見えます。これを直せるのは、意図して行う `analyze --full`
  （`make analyze-all FULL=1`）だけです。`make check-aggs` は読むだけで、各事業者の最新の日を
  元データと比べます。

### 各日を、その日の時刻表で判断する

事業者は時刻表を差し替えます。過去の日をいまの時刻表で判断すると、便、予定時刻、運転間隔を
取り違えます。そのため、各報告はその運行日に有効な時刻表と結びつけます
（`pipeline/timetable_in_force.py`）。読み込んだ時刻表のうち、フィードの日付か、なければ
カレンダーがその日を含む最新のものです。

- **すべての時刻表のアーカイブ。** 事業者が読み込んだ時刻表はすべて、内容ハッシュのもとで
  ClickHouse に保存します。停車時刻、ダイヤ、カレンダーです（`static_stop_times_archive`、
  `static_schedule_archive`、`static_calendar_archive`）。`static_version_map` は各版の名前が
  どの内容だったかを、`static_version_spans` は各名前が含む日を記録します。Postgres はこの対応を
  `static_version_contents` に写します。そのため、定義の刻印は ClickHouse を読まずに時刻表の
  内容を示せます。
- **アーカイブの保存。** `analyze` は、読み込み中の時刻表の内容か期間が記録にないとき、それを
  アーカイブします。`load_static` は、入ってくる時刻表の期間を記録します。カレンダーだけを取り
  直した時刻表が同じ版の名前で届いたときは、`static_calendar_archive` が最初のカレンダーを
  保ちます。
- **付け替えた行。** ある日に有効な時刻表が、その日の行を取り込んだときの時刻表と違う場合、
  `analyze` はその日の行を正しい時刻表のもとに振り分け、`updates_filed` に書きます
  （`pipeline/refiled.py`）。`updates_filed_dates` が振り分けを変わっていないと示す間は、
  analyze 自身の読み出しとその場の走査が、そこから読みます。
- **計画便は保存し、計算し直さない。** `planned_trips_daily` は、各日を計画する時刻表が読み込まれ
  ている間に、その日の計画便を保存します（`pipeline/planned_trips.py`）。`load_static` は新しい
  時刻表に置き換える前に、出ていく時刻表の日を保存します。そのため、時刻表を読み込み直しても、
  運行率から過去の日は落ちません。最初の保存より前の日は、何も作り直せません。`analyze` は毎回、読み込み中の時刻表が含む過去の
  日のうち、まだ保存した数がない日も保存します。進行中の日は、その日に読み込んだ最新の時刻表に
  従います。
- **代わりに払うもの。** アーカイブが持つのは、保存を始めたあとに読み込んだものだけです。記録
  した時刻表のどれも含まない日は、その行を取り込んだときの時刻表のままです。運行間隔の質のように
  その日自身のカレンダーが必要な数値は、アーカイブにそれがない日を除き、その日数を示します。
  埋め戻しのスクリプトと、各テーブルに必要なスキーマの手順は
  [運用 ▸ データの読み込み](operations.ja.md#データの読み込み)にあります。

### 停留所の発着ごとに報告を1つ、除外のあとで

停留所の発着（1つの便の、1つの停留所での、1つの運行日の発着）は、何度も取得されます。取得の
たびに数えると、便の重みが取得の回数で変わってしまいます。そのため、各発着は妥当な範囲の最新の
報告、つまりフィードの最後の言葉だけを残します。その前に、120分を超えて早い、または遅い報告を
捨てます（`pipeline/db.py` の `MAX_PLAUSIBLE_DELAY_SEC`）。こうした報告は止まったフィードや
古いフィードから来ます。残しておくと、発着の最後の言葉になりかねません。

- **場所。** 重複の排除は、集計の SQL（`pipeline/agg_sql.py`）で取得時刻についての `argMax`
  として行います。
- **代わりに払うもの。** 最新の報告も、フィードの予測であって、観測した発車ではありません。
  算出方法の[値の根拠](methodology.md#値の根拠と検証の状況)がどの数値にもそう添えます。各決まり
  は算出方法の[処理](methodology.md#処理)の節にあります。

### 調査ノートと LLM

調査ノートは、カードから既製の分析を実行します。カードはツールと引数を指定するので、決定的な
SQL ツール（`pipeline.query.tools.dispatch`）へそのまま進み、モデルは関わりません。ログインした
読者のカードは `POST /api/{agency_id}/conversations/{cid}/messages` を通り、調査に保存されます。
ログインしていない読者のカードは `POST /api/{agency_id}/ask/card` を通り、何も保存されません。

自由記述の質問は `POST /api/{agency_id}/ask` に送られ、2段階で答えます。

1. **まずルール。** 固定のルール（`pipeline/query/router.py` の `match_rules`）が、見分けられる
   質問にモデルなしで答えます。
2. **残りを LLM に。** モデルの仕事は、同じツールの1つとその引数を選ぶか、断ることです
   （`pipeline/query/chat.py` の `chat_with_tools`）。数値はモデルではなく、ツールから来ます。

保存したカードへの追加質問（`POST /api/{agency_id}/conversations/{cid}/followup`）は、そのカード
の結果だけについて LLM に尋ね、ツールを再び実行することはありません。答えの中のすべての数値は
その結果までたどれる必要があり、たどれなければ答えを差し替えます
（`pipeline/query/hallucination_guard.py`）。

- **理由。** アプリが示す数値は、再現できなければなりません。決定的なツールは毎回同じ答えを返す
  ため、モデルには振り分けだけを任せます。
- **条件。** どちらの LLM の段階も、次のすべてを満たすときだけ動きます。
  - キルスイッチが許している（`ask_llm_enabled`、追加質問ではさらに `ask_followup_enabled`）。
  - プロバイダーのキーが設定されている（`/api/config` は、キーと `ask_llm_enabled` の両方を
    `llm_enabled` としてまとめて報告します）。
  - 呼び出し元が、管理者が承認したアカウントでログインしている。

リクエストの経路とファイル単位の詳細は、[調査ノートの手引き](features/ask-tab.ja.md)に
あります。

### フラグ、監査、実行の記録

アプリは1人で運用します。そのため、自分が何をしたかを記録し、デプロイなしで機能を止められる
ようにしています。

- **フラグ。** どのキルスイッチも、読む道は `pipeline/flags.py` の1つだけです。管理画面から設定
  した `feature_flags` の行が、環境変数の既定を上書きします。読み出しは各プロセスで30秒キャッシュ
  し、テーブルやデータベースがなければ環境変数の既定に戻ります。フラグの一覧は
  [運用](operations.ja.md#機能のキルスイッチ)にあります。
- **監査。** `api/admin_audit.py` は、管理者のすべての変更を、変更前と変更後の値とともに
  `admin_audit` に記録します。記録は変更と一緒にコミットされ、書けなくても、終わった変更を
  エラーにすることはありません。
- **実行の記録。** `pipeline/runs.py` は、すべてのパイプラインのジョブを `pipeline_runs` に記録
  します。ほかのプロセスがロックを持っていたために飛ばした実行も含みます。各行は単独でコミット
  するため、失敗したジョブも行を残し、記録の失敗がジョブを止めることはありません。

## ライブと履歴

- 本番のコレクターは Oracle です。取得の結果を API へ送り、API はそれを `updates_live` に
  持ちます。コレクターは日ごとのアーカイブも R2 へアップロードします。
- 毎日の cron ポークが、締まった JST の日を `updates`（履歴）へ昇格させ、集計を作り直します。
  スタンドアロンのデプロイでは、ポーラーがこれを行います。昇格した写しは送られてきた取得だけを
  持ち、後からその日の完全なアーカイブを読む取り込みがそれを置き換えます。
- コレクターからのストリーミングがない場合、`ingest_live` はポークごとにライブの取得を1回
  行います。
- 事業者の GTFS-RT 運行情報（Service Alerts、任意の `alerts_url`）は Postgres の
  `service_alerts` に入ります。スタンドアロンのポーラーからは5分ごと、cron ポークでは1回ごと、
  手作業では `gtfs_pipeline.py ingest_alerts` で取り込みます
  （[annotations.ja.md](features/annotations.ja.md#サービスアラート)）。

各テーブルをどのコマンドが埋めるか、まだライブの写しのままの日をどうするかは、
[運用 ▸ データの読み込み](operations.ja.md#データの読み込み)にあります。

## API

主なエンドポイントは次のとおりです。

| エンドポイント | 用途 |
| --- | --- |
| `GET /health` | 死活の確認 |
| `GET /health/ready` | 準備の確認：両方のデータベースが応答すれば 200、そうでなければ応答しない方を示して 503 |
| `GET /api/agencies` | 事業者の一覧 |
| `GET /api/{agency_id}/delays/live` | 最新のリアルタイムの遅延 |
| `GET /api/{agency_id}/reports/{type}` | レポートのデータまたは CSV。協議会レポートは `format=xlsx` か `pptx` でも、系統の表は `format=xlsx` でも出せます（凍結した機能）。[手引き](features/office-exports.ja.md) |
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
| `/api/admin/snapshots*`, `GET /api/snapshots/{id}`, `GET /api/snapshots/{id}/today`, `GET /api/snapshots/{id}/export` | 固定したスナップショット：管理者が作成、一覧、削除します。リンクを知っていれば誰でも、1 件のスナップショット、その問い合わせの今日の数値、協議会レポートの Excel と PowerPoint のファイル（凍結した機能）を読めます。[手引き](features/snapshots.ja.md) |
| `GET /api/places`, `GET /api/places/of-stop`, `GET /api/places/{place_id}` | 画面「停留所（全事業者）」：1 つの停留所を、そこを通るすべての事業者にわたって読みます。名前から、または事業者の停留所から引けます。[手引き](features/places.ja.md) |
| `GET /api/corridors`, `GET /api/corridors/{id}`, `/api/admin/corridors*` | 画面「路線軸（全事業者）」：管理者が定めた停留所の連なりを、それに沿って走るすべての事業者にわたって読みます。[手引き](features/corridors.ja.md) |
| `GET /api/experiments`, `GET /api/experiments/{id}`, `/api/admin/experiments*` | 画面「実証運行の評価」：管理者が定めた実証運行の対象系統と対照系統を、その前、最中、後で読みます（凍結した機能）。[手引き](features/experiments.ja.md) |
| `/api/admin/ridership*` | 乗降データ：管理者がアップロードした、停留所と時間帯ごとの乗車人数の集計と、各系統のカバー率。10 未満の人数は保存しません（凍結した機能）。[手引き](features/ridership.ja.md) |
| `GET /api/{agency_id}/annotations`, `/api/admin/annotations*` | 推移グラフの注記：祝日、時刻表のバージョン、大雨、フィードの欠け、ライブの観測だけの日を各情報源から読み、管理者のメモを加えます。[手引き](features/annotations.ja.md) |
| `/api/admin/ask/*` | Ask の問い合わせログとファネル |
| `/api/admin/architecture/*` | 製品内のアーキテクチャのページに `docs/features/*.md` を配信 |

ほとんどのデータのエンドポイントは、`from`、`to`、`dow`、`time_band`、`service`、`routes` の
絞り込みを受け付けます。`OPENAPI_DOCS_ENABLED` がオンの間は、FastAPI が `/docs` で API の文書を
配信します（[機能のキルスイッチ](operations.ja.md#機能のキルスイッチ)）。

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
