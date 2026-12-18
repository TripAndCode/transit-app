# 運用

[English](operations.md) | 日本語

データの読み込み、コマンド、デプロイの設定をまとめています。手元で動かすまでは
[README](../README.ja.md#ローカルで動かす) にあります。各テーブルがデータの流れのどこにあるかは
[アーキテクチャ](architecture.ja.md)に、1 台のホストで動かす手順は
[自治体・研究室向けデプロイ手順](deploy-standalone.md)にあります。

## データの読み込み

履歴とライブのデータは次のように読み込みます。

```bash
make catch-up-from-r2 APPLY=1 ANALYZE=1               # history: closed days from the R2 archive
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # the same, for an empty database: its last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

### 履歴

履歴は、R2 にあるコレクターの日次アーカイブから来ます（`OBJECT_STORE_*` 変数。`make doctor`
がそれらを報告します）。追いつき処理は、各事業者について、`updates` の最新の行より後のアーカイブ
済みの日を取り込みます。その間に R2 の新しい時刻表を読み込むので、各日はその日に有効な時刻表と
結び付きます。最後に集計を作ります。

- `APPLY=1` がなければ、計画（日、時刻表の読み込み、ダウンロードの大きさ）を表示するだけで、
  何も変えません。規則は `scripts/catch_up_from_r2.py` の docstring にあります。
- ブートストラップ直後のような空のデータベースでは、最初の実行に `SEED_DAYS` が要ります。
- `AGENCY="1 9"` で一部の事業者に絞れます。
- 計画が `REFUSED` と示す事業者があると、適用全体が止まります。`AGENCY=` でその事業者を外すか、
  先にその拒否に対処します。

そのあと `make check-aggs` で、集計が最新の日まで届いていることを確かめます。

### ライブの日と昇格した日

ライブのデータは `updates_live` に入ります。本番ではコレクターが送ってくるもの、手元では
`refresh-static` で各事業者の時刻表を読み込んだあとの `ingest_live` です。これが今日の画面を
支えます。日が締まると、昇格がそれを `updates` へ写し、次の analyze が集計します。昇格は
cron ポーク、管理画面からの取り込みの実行、スタンドアロンのポーラーのいずれかで動きます。

昇格した写しは、コレクターが送ったポーリングだけを持ちます。後でその日の完全なアーカイブを読む
アーカイブ取り込みが、それを置き換えます（何をもって完全とするかは `pipeline/archive_replace.py`
が定めます）。`make check-aggs` は、まだライブの写しのままの日を一覧にします。追いつき処理は
最新の行の後から始まるので、昇格した日までは遡りません。その日を置き換える手順は次のとおりです。

1. `static_join` の事業者で、その日以降に時刻表が変わっている場合は、先にその日に有効な時刻表を
   読み込みます。そうしないと、行は新しい方の時刻表と結び付きます。
2. その日の 2 つの tarball を両方含むフォルダーを、`make ingest FOLDER=<dir> AGENCY_ID=<id>`
   で取り込みます。
3. `make analyze-all` を実行します。

### 事業者を追加する

`add_agency` は、GTFS-RT の TripUpdates フィードと GTFS 静的 zip から事業者を追加します。

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

- 事業者の名前とタイムゾーンは、zip の `agency.txt` から取ります。`agency.txt` に複数の事業者が
  あるか、1 つもない場合は `--name` を渡します。
- `--probe-seconds`（既定 120）の間、`POLL_INTERVAL_SEC` ごとにフィードをポーリングします。
  フィードの StopTimeUpdate の 80% 以上が `(trip_id, stop_sequence)` で `stop_times.txt` と
  結合できる場合だけ、事業者を追加します。これは `static_join` の取り込みが行う結合です。
- 続いて、計測した時刻表を読み込みます。最も多いポーリングに十分な StopTimeUpdate があれば、
  フィードの RT 項目の充足度の判定も記録します。足りなければ、ポーラーが 1 時間ごとに行う
  再調査がそれを記録します。
- 拒否されると、理由を調査の報告とともに表示し、0 以外で終了し、何も追加しません。`--dry-run`
  は同じ報告を表示し、何も書きません。
- 調査の間に何も送ってこないフィードは、運行が始まるまで拒否されます。`--accept-empty` を
  付ければ、そのまま追加します。
- 事業者は追加されたものの時刻表の読み込みに失敗した場合、事業者は残り、コマンドは 1 で
  終了します。`refresh-static --agency-id <id>` が時刻表を読み込むまで、取り込みはその事業者を
  拒否します。
- `--static-url` がなければ、`add_agency --name … --feed-url …` は戦略なしで行を挿入するので、
  そのフィードは `aomori_regex` として読まれます。

それぞれの判定の意味と、どう対処するかは、スタンドアロン手順の
[事業者を追加する](deploy-standalone.md#3-事業者を追加する)にあります。

### 保存した行を修復する

これらのツールは、`updates` がすでに持つ行を、テーブル全体にわたって書き換えます。通常の運用では
必要ありません。保存された行が誤っているとわかっている場合だけ実行し、そのあと
`make analyze-all FULL=1 && make check-aggs` を実行します。

- `scripts/repair_archive_rows.py` は、アーカイブから取り込んだ行を、今のアーカイブ取り込みが
  付ける値にそろえます。各ファイル自身のフィードのヘッダーから読む `captured_at` と、
  `static_join` の事業者では、時刻表を読み込む前に取り込んだ行の時刻表の項目です。先に、各
  `static_join` 事業者の現在の時刻表を読み込みます。
  - 対象は `CLICKHOUSE_*` と `DATABASE_URL` が指すもので、その両方を表示します。
  - `--apply` がなければ読むだけです。事業者ごとに、動く行、時刻表が埋める空の行、作り直しに
    要るディスクを報告します。
  - `--apply` は `updates` をパーティションごとに `updates_repair` へ写し、その写しを確かめてから
    `EXCHANGE TABLES` で入れ替えます。元の行は、`updates_repair` を削除するまでそこに残ります。
  - 途中で止まった実行は、同じオプションに `--resume` を付けて再実行すれば仕上がります。
  - `--extra-static 8=path/to/gtfs_static_20260816.zip` は、廃止された便のために古い時刻表を
    加えます。詳しくはスクリプトの docstring にあります。
- `gtfs_pipeline.py restamp_archive` は、アーカイブから取り込んだ行に、今のアーカイブ取り込みが
  付ける時刻を付け直します。計画を表示し、`--apply` がなければ何も書きません。

`make fetch-ingest` は、Oracle のコレクターがまだ持っているアーカイブ、つまりまだ R2 へ
アップロードしていない日を取り込み直します。コレクターの VM への SSH アクセスが必要です。

### 時刻表アーカイブの保守

ClickHouse は、事業者が読み込んだ時刻表をすべて保管します。そのおかげで、各日をその日の時刻表で
判断できます（[アーキテクチャ](architecture.ja.md#各日をその日の時刻表で判断する)）。次の手順は、
そのアーカイブを欠けのない状態に保ちます。各スクリプトは書き込む予定のものを報告し、`--apply`
を付けたときだけ書き込みます。規則はそれぞれの docstring にあります。

- アーカイブのテーブル、または滞留と所要時間のテーブルより前からある ClickHouse には、次の
  `load_static` か `analyze` の前にスキーマを適用します。`make ch-bootstrap` か、デプロイの
  スキーマの手順で適用します。
- `static_version_contents` のない Postgres には、次の `load_static` か `analyze` の前に
  `make migrate` が要ります。
- `scripts/backfill_timetable_archive.py` は、アーカイブが保管を始める前に読み込まれた版名に
  ついて、残してある静的 zip からアーカイブを埋めます。各 zip は、`--scratch-database-url` が
  指す使い捨ての、マイグレーション済みの Postgres に読み込みます。
  - `--headways` は、アーカイブ済みの時刻表のうち、今の `agg_route_headway` の版で運行間隔が
    保管されていないものについて、運行間隔を記録し直します。
  - `--calendars` は、カレンダーを保管するようになる前にアーカイブされた時刻表のカレンダーを
    保管します。
- `scripts/fill_version_contents.py` は、`static_version_contents` という写しができる前に書かれた
  対応を、そこへ写します。
- `scripts/write_refiled_history.py` は、analyze の作り直しの範囲の外にある、付け替えた日を
  書き込みます（`pipeline/refiled.py`）。付け替えの規則（`pipeline.refiled.RULES`）が変わる
  たびに、もう一度実行します。
- `scripts/fill_planned_stop_events.py` は、停留所の発着を便と一緒に保存するようになる前に
  保存された日について、計画上の発着を計算します。その日に有効な時刻表のカレンダーがアーカイブ
  済みで、その時刻表の計画上の便数がその日の保存済みの便数と一致する日だけを埋めます。

## コマンド

Make は `.env` を自分で読み、その値はシェルの環境変数より優先されます。別のデータベースに
向けるには、ターゲットの後に変数を渡します（`make analyze-all DATABASE_URL=…`）。

### 準備と起動

| コマンド | 用途 |
| --- | --- |
| `make bootstrap` | 初回の準備（繰り返しても安全）。依存関係を入れ、`.env` がなければ `.env.example` から作り、`DATABASE_URL` が空のままなら止まり、`make db` と `make seed-agencies` を実行し、SPA をビルドして組み込み、gitleaks フックをインストールする。データは読み込まない |
| `make doctor` | 環境、ポート、データベース、ビルド済みの SPA を確かめる |
| `make serve` | 組み込んだ SPA を配信する API を、`PORT`（既定 8000）で自動再読み込み付きで動かす。`LOCAL_RT_POLL=1` なら、全事業者の `ingest_live` も 30 秒ごとに実行する（`LOCAL_RT_POLL_INTERVAL_SEC`） |
| `make bake` | Vite のビルドを `api/static` へ写し、本番のイメージと同じく、API が SPA を同じオリジンから配信できるようにする |
| `make db` | Postgres/PostGIS と ClickHouse をビルドして起動し、両方が応答するまで待ってから、Postgres のマイグレーションと ClickHouse のスキーマを適用 |
| `make db-down` | データベースを止める（ボリュームは残す） |
| `make ch-bootstrap` | ClickHouse のスキーマを適用 |
| `make migrate` | 未適用の Postgres マイグレーションを適用 |
| `make migrate-down CONFIRM=1` | 最新のマイグレーションを 1 つ戻す（`TARGET=<version>` で、その版の手前まで戻す）。`CONFIRM=1` がなければ、対象のデータベースを表示して 1 で終了する |
| `make check-migrations` | 未適用のマイグレーションを報告し、スキーマが遅れていれば 0 以外で終了する |
| `make seed-agencies` | `agencies.csv` から事業者を追加・更新する（別のファイルは `CSV=<file>`）。繰り返しても同じ結果になる |

### 開発する

```bash
make check                  # fmt-check, lint, typecheck, then test on a throwaway database pair
scripts/run_integration_tests.sh tests/query/test_tool_queries.py -v
scripts/run_full_ci.sh      # CI's backend job, on its own Postgres/ClickHouse pair
```

フロントエンドをホットリロードで開発するときは、`make serve` と並べて
`make frontend-dev` を動かします（`:5173` の Vite で、API へのリクエストはプロキシされます）。
Vite 経由でログインするには、`.env` に `FRONTEND_BASE_URL=http://localhost:5173` を
設定します。OAuth のコールバックはこれまでどおり `:8000` に届き、ログイン後は `:5173` に
戻ります。CI が実行するチェックの一覧と、テストが触ってよいデータベースは
[`AGENTS.md`](../AGENTS.md)（英語）にあります。

### 読み込みと集計

| コマンド | 用途 |
| --- | --- |
| `make load_static STATIC_PATH=./raw_archives_static` | 静的 GTFS を読み込む |
| `make ingest FOLDER=./raw_archives` | リアルタイムのアーカイブを読み込む（`static_join` の事業者は時刻表を先に） |
| `make analyze` | 1 事業者の変わった日を作り直す（`FULL=1` ですべての日） |
| `make analyze-all` | 全事業者の変わった日の集計を作り直す（`FULL=1` ですべての日） |
| `make catch-up-from-r2` | 全事業者を R2 から追いつかせる計画を立てる。時刻表の読み込みを日ごとに挟む（`APPLY=1` で実行、`ANALYZE=1` で実行後に集計、`ALLOW_GAPS=1` で R2 にない日を飛ばし、行のない日の後に時刻表を読み込む、`SEED_DAYS=3` で行のない事業者を JST で 3 日前から始める、`AGENCY="8 53"` で絞る） |
| `make check-aggs` | 古くなった集計テーブルを検出し、まだライブの写しのままの日を一覧にする |
| `make fetch` | Oracle のコレクターから、まだ R2 へアップロードしていないアーカイブと、各事業者の現在の静的 zip を写す。手元に履歴の写しを作り直すことはできないので、それには R2 から同期する |
| `make fetch-ingest` | Oracle のアーカイブを取得し、手元のパイプライン全体を実行（`SINCE=YYYYMMDD` でその日以降の RT アーカイブだけを取得。事業者ごとの配置のときだけ） |
| `make sync-r2` | `make fetch` の後に、手元の `raw_archives` と `raw_archives_static` を R2 へ写す。コレクターがアップロードしなかったときの代わりの手段 |
| `make ingest-ml` | ML 用のバケット（`ML_STORE_*`）から、最新の ML の予測、評価、GTFS-RT のバリデーターの集計を Postgres へ取り込む。繰り返しても同じ結果になる |
| `make ingest-weather` | 日次の気象観測を取り込む（`WEATHER_INGEST_ENABLED` のキルスイッチで止まる） |
| `make reprobe-rt-coverage` | RT 項目の充足度の判定が欠けている、否定された、または失効しかけている事業者を再調査する。運行時間帯にしか調査しないので、毎日午前の遅めの時間に予定する |

### レポートと保存期間

| コマンド | 用途 |
| --- | --- |
| `make digest` | 前日（JST）の日次の遅延ダイジェスト（Markdown、日英）を作る（`DAY=YYYY-MM-DD`、`LOCALE=en`）。`TO="slack email"` なら代わりに送る |
| `make deliver-council-report` | 前月の協議会向けサマリーを各事業者に 1 回メールで送る（別の月は `MONTH=YYYY-MM`）。凍結した機能 |
| `make prune-query-log` | 90 日より古い `ask_query_log` の行を削除（API も毎日実行） |
| `make prune-pipeline-runs` | 90 日より古い `pipeline_runs` の行を削除 |
| `make prune-admin-audit` | 400 日より古い `admin_audit` の行を削除（本番の `updates` の保存期間。API も毎日実行） |
| `make prune-personal-data` | 25 か月より古い利用回数とログイン履歴、期限切れのセッションを削除（API も毎日実行） |
| `make check-hash-token-cleanup` | `sessions.sid` の生の列をもう削除してよいかを報告する。読むだけ |

### リポジトリとツール

| コマンド | 用途 |
| --- | --- |
| `make hooks` | 必須の gitleaks pre-commit フックをインストール、確認 |
| `make verify-secrets` | git の全履歴を gitleaks でその場でスキャン |
| `make verify-secrets-all-branches` | HEAD だけでなく、すべてのブランチとタグを gitleaks でスキャン |
| `make geosql-up` | 任意の手元用 GeoSQL/Dekart（空間 SQL のツール）を起動 |
| `make geosql-down` | GeoSQL/Dekart を止める |
| `make oracle-tests` | Oracle のコレクターのシェルのテストを実行 |
| `make git-cleanup` | 手元の Git の古いものの片付けを下見する |
| `make git-cleanup-apply` | 手元の Git の安全な片付けを適用する |
| `make ask-eval` | Ask の正解セットに保存されたシグネチャが、今の正規化とまだ一致するかを確かめる（データベース不要。pytest でも実行される） |
| `make capture-user-manual` | 利用者マニュアルのスクリーンショットを、ログインしていない読者として撮る。先に本番用のバンドルをビルドして組み込む |

### パイプラインのサブコマンド

`poetry run python gtfs_pipeline.py <command>` として実行します。それぞれのオプションは
`--help` が示します。make ターゲットもあるコマンドがありますが、そのターゲットはすべての
フラグを渡すわけではありません。

| コマンド | 用途 |
| --- | --- |
| `schema-up` | `migrate up` のあと、ClickHouse のスキーマを適用 |
| `migrate up`、`migrate down` | Postgres のマイグレーションを適用する、または戻す。`--allow-destructive-up <version>`（または `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2`）は、データベースの保存期間の下限より古いデータを失う未適用の up マイグレーションの実行を許す。`--force-destructive` は down マイグレーションについて同じことをする（`db/migrations/README.md`） |
| `refresh-static` | 提供元に新しい時刻表があるとき、各事業者の時刻表を取得して読み込む（`--agency-id <id>`。`--force` なら新しくなくても読み込む） |
| `ingest_live` | 各事業者のライブのフィードを 1 回取得し、`updates_live` へ取り込む（`--agency-id <id>`） |
| `poll` | スタンドアロンのポーラー。有効なすべての事業者のフィードをポーリングし、アーカイブして取り込む（間隔は `--interval`、なければ `POLL_INTERVAL_SEC`、なければ 60 秒。保存先は `--archive-dir`、なければ `POLLER_ARCHIVE_DIR`、なければ `./archive`） |
| `ingest_alerts` | 各事業者の GTFS-RT の運行情報フィード（その `alerts_url`）を 1 回読む |
| `rebuild_places` | すべての事業者の停留所から、事業者をまたぐ地点を作り直す |
| `add_agency` | [事業者を追加する](#事業者を追加する)を参照 |
| `restamp_archive` | [保存した行を修復する](#保存した行を修復する)を参照 |
| `prune-updates` | 集計がそろっている、保存期間を過ぎた ClickHouse の `updates` の月を削除する。`updates_prune_enabled` がオンでなければ何も削除しない。`--dry-run` は削除する予定のものを一覧にする |

手元のデータベースのデータを完全に消すには `docker compose down -v` を使います。これは破壊的な
操作で、通常のリセットの手順には含まれません。

## 設定

`.env.example` は、挙げた各変数にコメントを付けています。これを `.env` へ写し、環境に必要なもの
だけを設定します。下の表は、`.env.example` にない変数も挙げています。このファイルは Make が
Make の構文として、docker compose が dotenv として読むので、`NAME=value` の素朴な行だけに
します。引用符も `$` も使わず、コメントは独立した行に書きます。

| 変数 | 設定するもの |
| --- | --- |
| `DATABASE_URL`、`CLICKHOUSE_*` | データベースへの接続。`DATABASE_URL` には既定値がないので、データベースを使うコマンドはどれも必要とする。`.env.example` に手元の値がコメントアウトして書いてある |
| `POSTGRES_PASSWORD` | 手元の compose の Postgres と、デプロイした Postgres のパスワード。外部に公開する前に既定値から変える |
| `CHAT_PROVIDERS`、`GEMINI_*`、`OPENAI_*` | Ask のプロバイダーの順番（回数制限、接続エラー、タイムアウトのときに次へ移る）と、各プロバイダーのキー、モデル、ベース URL |
| `ASK_CHAT_ALLOWED_PROVIDERS` | Ask のモデルの段で使えるプロバイダーの厳密な許可リスト。未設定なら、順番に並ぶどのプロバイダーも答えられる |
| `ASK_FOLLOWUP_PROVIDERS` | 追加の質問への回答に使えるプロバイダー（既定 `gemini,openai`）。加えるのは `scripts/followup_eval.py` に合格してから |
| `CORS_ORIGINS` | 許可するオリジン。分けてデプロイする場合か、Vite の開発サーバーを使う場合だけ要る |
| `FORWARDED_HOPS` | API の前にあって `X-Forwarded-For` に追記するプロキシの数。`0` ならこのヘッダーを無視する |
| `CRON_SECRET` | cron のエンドポイントのシークレット（下記） |
| `COLLECTOR_INGEST_SECRET`、`COLLECTOR_INGEST_MAX_TIME` | コレクターから API へ送るときの共有シークレットと、コレクター側の送信のタイムアウト（秒） |
| `OBJECT_STORE_*` | R2 のアーカイブのバケットとその認証情報。`make catch-up-from-r2` や `make sync-r2` など、アーカイブを読み書きするすべてのコマンドが使う。データベースを埋めるだけなら読み取り専用のキーで足りる |
| `ML_STORE_*` | ML 用のバケット。cron の一巡と `make ingest-ml` が読む。未設定なら、アプリは予測とバリデーターの集計なしで動き、スコアカードはすべての月を未検証として扱う。読み取り専用のキーを渡す |
| `COLLECTOR_DATA_DIR`、`AGENCY_IDS`、`ORACLE_*` | コレクターの VM と、その事業者ごとのデータのディレクトリ（[インストールと更新](ops-monitoring-deploy.ja.md#インストールと更新)）、そこで `make fetch` と `make fetch-ingest` が順に処理する事業者（空白区切りの ID）。`AGENCY_IDS` が未設定なら、フィードの URL がある `agencies.csv` のすべての行を順に処理する |
| `AGENCY_ID` | `make ingest` と `make analyze` の対象の 1 事業者。コマンドラインで渡す。`.env` に書くと、それらのターゲットの実行がすべてその事業者に絞られる |
| `POLL_INTERVAL_SEC`、`POLLER_ARCHIVE_DIR`、`POLLER_PING_URL` | スタンドアロンのポーラーの間隔と保存先のフォルダー、その死活監視 |
| `BACKUP_*` | スタンドアロンの夜間バックアップ。保存先のフォルダー、残す数、死活監視と、専用の書き込みキーを使う任意のアップロード |
| `DELIVERY_*` | 定期配信に使う Slack の Webhook、メールサーバー、宛先の一覧 |
| `HC_PING_URL_*`、`ALERT_PING_URL`、`CRON_ALERT_PING_URL` | VPS の ML のジョブと Oracle のコレクターの死活監視。この `.env` ではなく、それぞれのホストに設定する |
| `SESSION_SIGNING_KEY`、`SESSION_COOKIE_NAME`、`SESSION_TTL_DAYS` | セッション。署名鍵の規則は下記 |
| `PUBLIC_BASE_URL`、`FRONTEND_BASE_URL`、`STANDALONE_PORT` | 公開のオリジン（OAuth のリダイレクト URI はこれをもとにする）、Vite の開発サーバー経由でログインするときだけ要るログイン後のリダイレクト先、スタンドアロン構成のホスト側のポート（`PUBLIC_BASE_URL` のポートと一緒に設定する） |
| `GOOGLE_CLIENT_*`、`GITHUB_CLIENT_*`、`ADMIN_EMAILS`、`DEFAULT_ADMIN_*` | 管理者のログイン（下記） |
| `OPS_STATUS_REPO` | 管理画面の状態ボードの `github` コレクターが読むチェックアウト（下記） |
| `FEEDBACK_URL` | サイドバーのフィードバックのリンク。`https://` のフォームか `mailto:` のアドレス。それ以外ならリンクを出さない |
| `VITE_API_BASE_URL`、`VITE_MAP_STYLE_URL` | ビルド時のフロントエンドの設定。別のオリジンにある API と、組み込みの背景地図（地理院地図と OSM）の代わりに使う MapLibre のスタイル URL |
| `LOG_LEVEL`、`PERF_SLOW_MS` | ログのレベル（既定 `INFO`）と、計測した処理が遅い処理の警告を記録するしきい値（既定 500 ミリ秒） |
| キルスイッチの環境変数 | その既定値。[機能のキルスイッチ](#機能のキルスイッチ)を参照 |

- `CHAT_PROVIDERS` に挙げたどのプロバイダーのキーもなくても、API は起動し、決定的な調査ノートを
  配信します。LLM を使う機能はオフのままで、`/api/config` は `llm_enabled: false` を報告します。
- `CRON_SECRET` は `POST /internal/cron/ingest` を守ります。このエンドポイントは、事業者ごとに
  `ingest_live`、昇格、analyze を実行します。`updates_live` は取得から 3 日で日を消すので、
  スタンドアロンのポーラーが動いていない環境では、外部のスケジューラーが JST の 0 時より後に
  1 日 1 回以上、`X-Cron-Secret` にシークレットを付けて呼ぶ必要があります。
- `SESSION_SIGNING_KEY` は、すべてのログイン方法（OAuth、または下の手元の管理者）に必要です。
  ログインが有効なのにこれが未設定か、公開されている開発用の既定値のままなら、起動を拒否します。
  `openssl rand -hex 32` で作ります。匿名だけのデプロイでは要りません。
- OAuth による管理者のログインには `GOOGLE_CLIENT_*` と `GITHUB_CLIENT_*` を使います。4 つの
  クライアントの変数は、すべて設定するか、どれも設定しないかのどちらかです。一部だけなら起動を
  拒否します。ログインは管理者専用です。SSO で新しい管理者を作る方法は `ADMIN_EMAILS` だけで、
  それ以外のアカウントは拒否されます。
- `DEFAULT_ADMIN_USERNAME` と `DEFAULT_ADMIN_PASSWORD` は、非常用の手元の管理者を作ります。両方が
  設定されている場合だけ作られ、起動のたびに作り直されます。OAuth の有無にかかわらず
  `SESSION_SIGNING_KEY` も必要です。ローテーションは `.env` を書き換えて再起動することで、OAuth
  のクライアントシークレットと同じ考え方です。
  - `DEFAULT_ADMIN_USERNAME` を、実際に使われている SSO ユーザーのメールアドレスにしないで
    ください。すでに OAuth と結び付いた実在のアカウントのメールアドレスは昇格させないので、
    衝突してもエラーを記録するだけで、そのアカウントには触れません。
- `OPS_STATUS_REPO` は、チェックアウトがコレクターの組み込みの既定のパスと異なる場合だけ要ります。
  そのパスがないホストで未設定のままだと、ボードの `github` タイルは実際の状態ではなく `unknown`
  を示します。
- 死活監視の URL は、それ自体が秘密情報です。知っている人は誰でも偽の正常を送れるので、本物の
  URL はコミットしないでください。

### 機能のキルスイッチ

各キーは、管理画面の機能フラグのページから上書きできます。解決とキャッシュの規則は
`pipeline/flags.py` が持ちます。「既定」は、上書きも環境変数も設定されていないときの値です。

| キー | 環境変数 | 既定 | 切り替えるもの |
| --- | --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | オン | Ask の規則の段。当てはまる質問にモデルなしで答える |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | オン | Ask のモデルの段と追加の質問への回答。`/api/config` の `llm_enabled` |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | オフ | 前の結果のデータだけから答える、追加の質問への回答（`ask_llm_enabled` と許可されたプロバイダーも必要） |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | オン | Ask が会話の前のやり取りを使うこと |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | オフ | 言い換えた質問が 1 つの行を共有する意図のキャッシュ（`ask_intent_cache`） |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | オン | Ask の質問を `ask_query_log` に書くこと |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | オフ | 気象の取り込みと、「要因」画面の雨のパネル |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | オフ | `/docs`、`/redoc`、`/openapi.json` |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | オフ | `/api/debug/perf`。オンの間は認証なしなので、開発用のみ |
| `ml_forecast` | `ML_FORECAST_ENABLED` | オフ | 予測のヒートマップと概要での ML の予測 |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | オフ | `prune-updates` が保存期間を過ぎた ClickHouse の生の `updates` を削除すること |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | オフ | 日次のダイジェストと月次の協議会レポートの送信 |

- `weather_ingest_enabled` がオフなら、雨のパネルは表示されず、`/weather_delay` も要求されません。
- `.env.example` は、手元の開発のために `openapi_docs_enabled` をオンにしています。何も設定しない
  デプロイはスキーマを公開しません。
- `ml_forecast` をオンにすると、`GET /api/{agency_id}/forecast/heatmap` と `/forecast/overview`
  は、`agg_route_forecast_ml` にある新しい予測でセルを埋め、`source: "ml"` の印を付けます。
  オフなら、すべてのセルが過去の実績に基づく基準値です。
- `prune-updates` が何を削除し、どうオンにするかは、`docs/ops-monitoring-deploy.ja.md` の保存期間の
  表にあります。
- `scheduled_delivery_enabled` がオフなら、`gtfs_pipeline.py digest --to slack|email` と
  `deliver-council-report` は何も送らず、何も記録しません。読者には購読に使うアカウントがないので、
  配信先はデプロイ自身の Slack チャンネルとアドレスの一覧です。設定は `docs/deploy-standalone.md`
  （「11. ダイジェストと月次レポートを配信する」）にあります。

### ログインと匿名モード

読者向けのすべてのページは、SSO を設定しているかどうかにかかわらず、ログインせずに使えます。
`POST /api/{agency_id}/delays/refresh` も同じで、呼び出し元ごとの回数制限（アドレスごと、
ログインしていればアカウントごと）と、事業者ごとの待ち時間のもとで動きます。管理のルートには
管理者のセッションが、アカウントのルート（`/api/me/*`、保存した会話）にはログインした呼び出し元が
必要です。

OAuth の変数をすべて未設定のままにすると SSO のログインはオフになり、ログインできるのは非常用の
アカウントだけです。それも、そのアカウントと `SESSION_SIGNING_KEY` が設定されている場合だけです。
どちらもなければ、アプリは匿名だけのモードで動きます。`.env`、API キー、OAuth のシークレット、
データベースのパスワード、秘密鍵はコミットしないでください。

### シークレットのスキャン

`make bootstrap` は、必須の gitleaks pre-commit フック（`.pre-commit-config.yaml`）を
インストールします。このフックは、各コミットが作られる前にステージされた内容をスキャンします。
フックをインストールできなければ、bootstrap は失敗します。

- クリーンなチェックアウトの後、新しいマシン、VPS のクローンでは、`make hooks` を実行し直します。
  同じクローンの worktree は 1 つの `.git/hooks` ディレクトリを共有するので、1 回の実行ですべてに
  効きます。
- `make doctor` は、フックがインストールされているかを報告します。
- `make verify-secrets` は、同じスキャナーを git の全履歴にその場で走らせます。CI の
  `secrets-scan.yml` は、すべてのプルリクエストと `main` へのプッシュでもう一度それを走らせ、
  フックなしで作られたコミットに対する最後の守りになります。

## GeoSQL / Dekart

`make geosql-up` は、探索的な空間 SQL のための手元の [Dekart](https://dekart.xyz/) を起動します。
手元だけのもので、`check`、`test`、`serve` には決して組み込みません。`tools/geosql/bootstrap.sh`
は、追加する接続文字列を表示します。これは `DATABASE_URL` から作られ、読み取り専用のセッション
を使います。接続先は開発用の Postgres/PostGIS のデータベースなので、他の開発用データベースへの
アクセスと同じ読み取り専用の規則が当てはまります（`AGENTS.md` を参照）。`make geosql-down` で
止めます。
