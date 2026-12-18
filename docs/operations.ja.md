# 運用

[English](operations.md) | 日本語

データの読み込み、コマンド、設定をまとめています。
[README](../README.ja.md#ローカルで動かす) で手元のコピーを動かし、
[自治体・研究室向けデプロイ手順](deploy-standalone.md)で 1 台のホストを動かします。コレクター、そのアラート、データの保存期間は
[コレクターとデータの保存期間の運用](ops-monitoring-deploy.ja.md)にあります。

## データの読み込み

```bash
make catch-up-from-r2 APPLY=1 ANALYZE=1               # history: closed days from the R2 archive
make catch-up-from-r2 SEED_DAYS=3 APPLY=1 ANALYZE=1   # the same, for an empty database: its last 3 days
poetry run python gtfs_pipeline.py refresh-static     # live: each agency's timetable first,
poetry run python gtfs_pipeline.py ingest_live        # then a sample of its feed into updates_live
```

### 履歴

履歴は、コレクターが R2 に置く日次のアーカイブ（`OBJECT_STORE_*`）から読み込みます。キャッチアップは事業者ごとに、`updates` の最新の行より後のアーカイブ済みの日を取り込み、その間にある R2 の新しい時刻表を読み込んでから、集計を作ります。

- `APPLY=1` がなければ、計画を表示するだけで何も変更しません。
- 空のデータベースは、最初の実行で `SEED_DAYS` が必要です。
- `AGENCY="1 9"` で対象を絞れます。計画で `REFUSED` と表示された事業者がいると、適用全体が止まります。その事業者を外すか、先に拒否の理由を解消してください。

そのあと `make check-aggs` で、集計が最新の日まで届いていることを確認します。

### ライブの日と昇格した日

ライブのデータは `updates_live` に入り（本番ではコレクターの送信、手元では `ingest_live`）、今日の画面に使われます。日が閉じると、昇格によって `updates` にコピーされ、次の analyze が集計します。

昇格したコピーには、コレクターが送った取得分しかありません。その日の完全なアーカイブを取り込むと置き換わります。ライブのコピーのままの日は `make check-aggs` が一覧にし、キャッチアップはそこまでさかのぼりません。置き換えるには次のようにします。

1. その日以降に時刻表が変わった `static_join` の事業者は、先にその日に有効だった時刻表を読み込みます。
2. その日の 2 つの tarball が入ったフォルダを取り込みます。
   `make ingest FOLDER=<dir> AGENCY_ID=<id>`
3. `make analyze-all` を実行します。

### 事業者を追加する

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

- 名前とタイムゾーンは zip の `agency.txt` から取ります。複数の事業者が載っている、または 1 つもない場合は `--name` を渡します。
- フィードを `--probe-seconds`（既定 120）の間ポーリングし、StopTimeUpdate の 80% 以上が `(trip_id, stop_sequence)` で `stop_times.txt` に結び付いたときだけ事業者を追加して、時刻表を読み込みます。
- 拒否されると理由を表示し、何も追加しません。`--dry-run` は報告するだけです。何も送ってこないフィードは、運行が始まるまで拒否されます（`--accept-empty` で上書き）。
- 時刻表の読み込みに失敗すると、事業者は残り、コマンドは 1 で終了します。`refresh-static --agency-id <id>` が成功するまで、取り込みは拒否されます。
- `--static-url` がなければ、そのフィードは `aomori_regex` として読まれます。
- まとめて追加するときは、`agencies.csv` と同じ列の CSV を書いて `make seed-agencies CSV=<file>` を実行し（繰り返しても安全です。`CSV` がなければ `agencies.csv` を読み込みます）、それぞれに `refresh-static --agency-id <id>` を実行します。

判定の意味は、デプロイ手順の[事業者を追加する](deploy-standalone.md#3-事業者を追加する)にあります。

### 保存した行を修復する

`updates` がすでに持つ行を書き換えます。保存した行が誤りだと分かっているときだけ実行し、そのあと
`make analyze-all FULL=1 && make check-aggs` を実行します。

- `scripts/repair_archive_rows.py` は、アーカイブから取り込んだ行を、今のアーカイブ取り込みが割り当てる内容（`captured_at`、`static_join` の事業者では時刻表のフィールド。先に現在の時刻表を読み込みます）にそろえます。対象のデータベースを表示します。`--apply` がなければ報告するだけです。`--apply` は検証済みのコピーに入れ替え、元の行は削除するまで `updates_repair` に残します。`--resume` は中断した実行を終わらせます。
- `gtfs_pipeline.py restamp_archive` はそれらの行を付け直します。書き込みには `--apply` が必要です。

### 時刻表アーカイブの保守

ClickHouse は事業者が読み込んだすべての時刻表を保持するので、各日はその日の時刻表で判断できます（[アーキテクチャ](architecture.ja.md#各日をその日の時刻表で判断する)）。アーカイブ用のテーブルができる前のデータベースは、次の `load_static` や `analyze` の前に `make ch-bootstrap` と `make migrate` が必要です。`scripts/` のバックフィル（`backfill_timetable_archive.py`、`fill_version_contents.py`、`write_refiled_history.py`、`fill_planned_stop_events.py`）は、`--apply` を付けたときだけ書き込みます。

## コマンド

Make は `.env` を自分で読み、その値がシェルの環境変数より優先されます。別のデータベースを対象にするには、ターゲットの後ろに変数を渡します。
`make analyze-all DATABASE_URL=…`

### 準備と起動

| コマンド | 用途 |
| --- | --- |
| `make bootstrap` | 初回用で、繰り返しても安全です。依存関係、`.env`、データベース、事業者、SPA、gitleaks のフック。データは読み込みません。結果は `make doctor` で確認します |
| `make serve` | `PORT`（既定 8000）で API をリロード付きで動かし、ビルド済みの SPA を配信します。`LOCAL_RT_POLL=1` なら 30 秒ごとの `ingest_live` も動かします |
| `make db`、`make db-down` | Postgres/PostGIS と ClickHouse を起動してマイグレーションとスキーマを適用する。ボリュームを残して停止する |
| `make ch-bootstrap`、`make migrate` | ClickHouse のスキーマを適用する。未適用の Postgres のマイグレーションを適用する |
| `make migrate-down CONFIRM=1` | 最新のマイグレーションを 1 つ戻す（`TARGET=<version>` は、そのバージョンの手前まで戻す） |

フロントエンドの開発では、`make serve` と並べて `make frontend-dev`（Vite、`:5173`）を動かし、Vite 経由でログインするには `FRONTEND_BASE_URL=http://localhost:5173` を設定します。CI のチェックは [`AGENTS.md`](../AGENTS.md)（英語）にあります。

### 読み込みと集計

| コマンド | 用途 |
| --- | --- |
| `make load_static STATIC_PATH=./raw_archives_static` | 静的 GTFS を読み込む |
| `make ingest FOLDER=./raw_archives` | リアルタイムのアーカイブを読み込む |
| `make analyze`、`make analyze-all` | 1 つまたはすべての事業者で、変わった日を再集計する（`FULL=1` はすべての日） |
| `make catch-up-from-r2` | すべての事業者を R2 に追い付かせる計画を表示する（[履歴](#履歴)。`ALLOW_GAPS=1` は R2 にない日を飛ばす） |
| `make check-aggs` | 古い集計と、ライブのコピーのままの日を検出する |
| `make fetch`、`make fetch-ingest` | まだ R2 にないアーカイブと現在の静的 zip をコレクターからコピーする（SSH が必要）。後者はそのあと手元のパイプライン全体を実行する（`SINCE=YYYYMMDD`）。どちらも履歴は作り直さないので、履歴は R2 から |
| `make sync-r2` | コレクターのアップロードが失敗したとき、手元のアーカイブを R2 にミラーする |
| `make ingest-ml`、`make ingest-weather` | ML の予測を取り込む（`ML_STORE_*`）。日次の天気を取り込む |
| `make reprobe-rt-coverage` | RT のフィールド網羅の判定がない、反証された、または失効が近い事業者を調べ直す。運行時間帯にしか調べないので、毎日午前の遅めに実行する |

### レポートと保存期間

`make digest` は日次の遅延ダイジェストを作ります（`TO="slack email"` で送信）。`make deliver-council-report` は月次の協議会向けまとめをメールで送ります。凍結した機能です。`make prune-query-log`、`prune-pipeline-runs`、`prune-admin-audit`、`prune-personal-data` は古い行を削除し、API はそのうち 3 つを毎日実行します。

### パイプラインのサブコマンド

`poetry run python gtfs_pipeline.py <command>` として実行します。オプションは `--help` にあります。

| コマンド | 用途 |
| --- | --- |
| `migrate up`、`migrate down` | `--allow-destructive-up <version>`（または `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2`）で、保存の下限より前のデータを失う未適用の up マイグレーションを実行できる。down は `--force-destructive`（`db/migrations/README.ja.md`） |
| `refresh-static` | 取得元に新しい時刻表があれば、各事業者の分を読み込む（`--agency-id`、`--force`） |
| `poll` | スタンドアロンのポーラー（`--interval`、なければ `POLL_INTERVAL_SEC`、なければ 60 秒。`--archive-dir`、なければ `POLLER_ARCHIVE_DIR`） |
| `prune-updates` | 古い ClickHouse の `updates` の月を削除する。[保存期間](ops-monitoring-deploy.ja.md#保存の下限と-updates-の削除)を参照 |

`docker compose down -v` は手元のデータベースのデータを削除します。破壊的な操作であり、通常のリセットには含まれません。

## 設定

`.env.example` にすべての変数がコメント付きで載っています。`.env` にコピーして、必要なものだけ設定します。Make はこのファイルを Make の構文で、docker compose は dotenv として読むので、`NAME=value` の単純な行にします。引用符も `$` も使わず、コメントは別の行に書きます。`.env.example` に書けない規則は次のとおりです。

- `DATABASE_URL` に既定値はありません。何かを公開する前に、既定の `POSTGRES_PASSWORD` を変えてください。
- `OBJECT_STORE_*` は R2 のアーカイブに触れるすべてのコマンドが使います。読み取り専用のキーでもデータベースを満たせます。`ML_STORE_*` が未設定なら、予測なしで動きます。
- `CHAT_PROVIDERS` のどのプロバイダーにもキーがなくても、API は決定的なノートブックを提供し、`/api/config` は `llm_enabled: false` を返します。`ASK_FOLLOWUP_PROVIDERS` には、`scripts/followup_eval.py` が通ってから追加してください。
- `AGENCY_ID` はコマンドラインで渡します。`.env` に書くと、すべての `make ingest` と `make analyze` がその事業者に限定されます。
- `CRON_SECRET` は `POST /internal/cron/ingest`（ライブの取り込み、昇格、analyze）を守ります。`updates_live` は 3 日で日ごとに削除されるので、スタンドアロンのポーラーがない環境では、JST の午前 0 時を過ぎてから少なくとも毎日、`X-Cron-Secret` にその値を付けて呼び出します。
- `SESSION_SIGNING_KEY` はどのログイン方法にも必要です。ログインが有効なのに未設定、または開発用の既定値のままだと、起動を拒否します。`openssl rand -hex 32` で作ります。匿名のみの運用では不要です。
- OAuth ログインは、`GOOGLE_CLIENT_*` と `GITHUB_CLIENT_*` の 4 つの変数をすべて設定するか、1 つも設定しないかのどちらかで、管理者専用です。SSO で管理者にする方法は `ADMIN_EMAILS` だけです。
- `DEFAULT_ADMIN_USERNAME` と `DEFAULT_ADMIN_PASSWORD` は、両方が設定されているときだけ、起動のたびに非常用のローカル管理者を作ります。`SESSION_SIGNING_KEY` も必要です。使用中の SSO ユーザーのメールは使わないでください。その場合はエラーを記録して、そのアカウントには触れません。
- `OPS_STATUS_REPO` は、管理画面のボードの `github` タイルが見るチェックアウトを指します。既定のパスがない環境で未設定だと、タイルは `unknown` になります。
- ping の URL（VPS とコレクターのホストに設定する `HC_PING_URL_*`、`ALERT_PING_URL`、`CRON_ALERT_PING_URL`）は持ち主であることを示す秘密です。持っている人は誰でも、偽の正常通知を送れます。コミットしないでください。

### 機能のキルスイッチ

管理画面のフラグのページで各キーを上書きできます（解決は `pipeline/flags.py` が担います）。「既定」は、上書きも環境変数もないときの値です。

| キー | 環境変数 | 既定 | 対象 |
| --- | --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | 有効 | Ask のルール段 |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | 有効 | Ask のモデル段とフォローアップ、`llm_enabled` |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | 無効 | フォローアップ（`ask_llm_enabled` も必要） |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | 有効 | Ask が前のやり取りを使うこと |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | 無効 | 意図のキャッシュ |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | 有効 | 質問を `ask_query_log` に書くこと |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | 無効 | 天気の取り込みと雨のパネル |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | 無効 | `/docs`、`/redoc`、`/openapi.json`（`.env.example` では有効） |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | 無効 | `/api/debug/perf`。有効の間は認証なしなので、開発専用 |
| `ml_forecast` | `ML_FORECAST_ENABLED` | 無効 | 予測のヒートマップと概要での ML の予測。無効だと、セルは過去の基準値を使う |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | 無効 | `prune-updates` が古い `updates` を削除すること |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | 無効 | 日次のダイジェストと月次の協議会向けレポート |

`scheduled_delivery_enabled` が無効だと、`digest --to slack|email` と `deliver-council-report` は何も送らず、何も記録しません。配信の設定は、[デプロイ手順](deploy-standalone.md)の「ダイジェストと月次レポートを配信する」にあります。

### ログインと匿名モード

読者向けのページはすべて、ログインなしで使えます。管理者向けのルートには管理者のセッションが必要です。OAuth の変数がすべて未設定なら非常用のアカウントだけがログインでき、それも未設定なら匿名のみになります。

### シークレットのスキャン

`make bootstrap` は必須の gitleaks の pre-commit フックを入れ、入れられなければ失敗します。クリーンなチェックアウトの後、新しいマシン、VPS のクローンでは、`make hooks` をもう一度実行します。入っているかどうかは `make doctor` で分かります。`make verify-secrets` は履歴全体をスキャンし、CI の `secrets-scan.yml` が最後の砦です。

## GeoSQL / Dekart

`make geosql-up` は、探索的な空間 SQL のための手元の [Dekart](https://dekart.xyz/) を起動し、`make geosql-down` で止めます。開発用データベースに接続するので、`AGENTS.md` の読み取り専用の規則が適用されます。
