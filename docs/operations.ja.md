# 運用

[English](operations.md) | 日本語

データの読み込み、make ターゲット、デプロイの設定をまとめています。手元で動かすまでは
[README](../README.ja.md#ローカルで試す) にあります。各テーブルがデータの流れのどこにあるかは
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

履歴は、R2 にあるコレクターの日次アーカイブから来ます（`.env` の 4 つの `OBJECT_STORE_*`
変数。`make doctor` がそれらを報告します）。追いつき処理は、各事業者について `updates` の最新の
行より後のアーカイブ済みの日を取り込みます。その間に R2 の新しい時刻表を読み込むので、各日は
その日に有効な時刻表と結び付きます。最後に集計を作ります。

- `APPLY=1` がなければ、計画（日、時刻表の読み込み、ダウンロードの大きさ）を表示するだけで何も
  変えません。規則は `scripts/catch_up_from_r2.py` の docstring にあります。
- ブートストラップのデータベースは空なので、最初の実行には `SEED_DAYS` が要ります。
- `AGENCY="1 9"` で一部の事業者に絞れます。
- 計画が `REFUSED` と示す事業者があると適用全体が止まるので、`AGENCY=` でその事業者を外すか、
  先にその拒否に対処します。

そのあと `make check-aggs` で、集計が最新の日まで届いていることを確かめます。

### ライブの日と昇格した日

ライブのデータは `updates_live` に入ります。本番ではコレクターが送ってくるもの、手元では
`ingest_live` です（先に `gtfs_pipeline.py refresh-static` で各事業者の時刻表を読み込みます）。
これが今日の画面を支えます。日が締まると、昇格（cron ポーク、管理画面からの取り込みの実行、
またはスタンドアロンのポーラー）がそれを `updates` へ写し、次の analyze が集計します。

その写しはコレクターが送ったポーリングだけを持つので、後にその日の完全なアーカイブを読む
アーカイブ取り込みがそれを置き換えます（何をもって完全とするかは `pipeline/archive_replace.py`
が定めます）。`make check-aggs` は、まだライブの写しのままの日を一覧にします。追いつき処理は
最新の行の後から始まるので、昇格した日までは遡りません。その日の 2 つの tarball を両方含む
フォルダーを `make ingest FOLDER=<dir> AGENCY_ID=<id>` で取り込み、続けて `make analyze-all` を
実行します。`static_join` の事業者でその日以降に時刻表が変わっている場合は、先にその日に有効な
時刻表を読み込みます。そうしないと、行は新しい方の時刻表と結び付きます。

### 事業者を追加する

GTFS-RT の TripUpdates フィードと GTFS 静的 zip から事業者を追加します。

```bash
poetry run python gtfs_pipeline.py add_agency \
  --feed-url "https://example.test/trip_updates.pb" --static-url "https://example.test/gtfs.zip"
```

事業者の名前とタイムゾーンは zip の `agency.txt` から設定します。`agency.txt` に複数の事業者が
あるか、名前がない場合は `--name` を渡します。`--probe-seconds`（既定 120）の間、
`POLL_INTERVAL_SEC` ごとにフィードをポーリングし、フィードの StopTimeUpdate の 80% 以上が
`(trip_id, stop_sequence)` で `stop_times.txt` と結合できる場合だけ事業者を追加します。これは
`static_join` の取り込みが行う結合です。続いて計測した時刻表を読み込み、最も多いポーリングに
十分な StopTimeUpdate があれば、フィードの RT 項目の充足度の判定を記録します。足りなければ、
ポーラーが 1 時間ごとに行う再調査がそれを記録します。

- 拒否されると、理由を調査の報告とともに表示し、0 以外で終了し、何も追加しません。`--dry-run`
  は同じ報告を表示し、何も書きません。
- 調査の間に何も送ってこないフィードは、運行が始まるまで拒否されます。`--accept-empty` を
  付ければ、そのまま追加します。
- 事業者は追加されたものの時刻表の読み込みに失敗した場合、事業者は残り、コマンドは 1 で終了し、
  `refresh-static --agency-id <id>` が時刻表を読み込むまで取り込みはその事業者を拒否します。
- `--static-url` がなければ、`add_agency --name … --feed-url …` は戦略なしで行を挿入するので、
  そのフィードは `aomori_regex` として読まれます。

それぞれの判定の意味と、どう対処するかは、スタンドアロン手順の
[事業者を追加する](deploy-standalone.md#3-事業者を追加する)にあります。

## 障害時のツール

これらは `updates` がすでに持つ行を、テーブル全体にわたって書き換えます。通常の運用では
必要ありません。保存された行が誤っているとわかっている場合だけ実行し、そのあと
`make analyze-all FULL=1 && make check-aggs` を実行します。

- `scripts/repair_archive_rows.py` は、アーカイブから取り込んだ行を、今のアーカイブ取り込みが
  付ける値にそろえます。各ファイル自身のフィードのヘッダーから読む `captured_at` と、
  `static_join` の事業者では時刻表を読み込む前に取り込んだ行の時刻表の項目です。そのため、先に
  各 `static_join` 事業者の現在の時刻表を読み込みます。
  - 対象は `CLICKHOUSE_*` と `DATABASE_URL` が指すもので、その両方を表示します。
  - `--apply` がなければ読むだけで、事業者ごとに、動く行、時刻表が埋める空の行、作り直しに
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

## コマンド

| コマンド | 用途 |
| --- | --- |
| `make db` | Postgres/PostGIS と ClickHouse をビルドして起動し、両方が応答するまで待ってから、Postgres のマイグレーションと ClickHouse のスキーマを適用 |
| `make db-down` | データベースを止める（ボリュームは残す） |
| `make migrate` | 未適用の Postgres マイグレーションを適用 |
| `make load_static STATIC_PATH=./raw_archives_static` | 静的 GTFS を読み込む |
| `make ingest FOLDER=./raw_archives` | リアルタイムのアーカイブを読み込む（`static_join` の事業者は時刻表を先に） |
| `make analyze` | 1 事業者の変わった日を作り直す（`FULL=1` ですべての日） |
| `make analyze-all` | 全事業者の変わった日の集計を作り直す（`FULL=1` ですべての日） |
| `make fetch-ingest` | Oracle のアーカイブを取得し、手元のパイプライン全体を実行（`SINCE=YYYYMMDD` でその日以降の RT アーカイブだけを取得。事業者ごとの配置のときだけ） |
| `make catch-up-from-r2` | 全事業者を R2 から追いつかせる計画を立てる。時刻表の読み込みを日ごとに挟む（`APPLY=1` で実行、`ANALYZE=1` で実行後に集計、`ALLOW_GAPS=1` で R2 にない日を飛ばし、行のない日の後に時刻表を読み込む、`SEED_DAYS=3` で行のない事業者を JST で 3 日前から始める、`AGENCY="8 53"` で絞る） |
| `make check-aggs` | 古くなった集計テーブルを検出し、まだライブの写しのままの日を一覧にする |
| `make digest` | 日次の遅延ダイジェスト（Markdown、日英）を作る。`TO="slack email"` なら代わりに送る |
| `make deliver-council-report` | 前月の協議会向けサマリーを各事業者に 1 回メールで送る（別の月は `MONTH=YYYY-MM`）。凍結した機能 |
| `make ingest-weather` | 日次の気象観測を取り込む（`WEATHER_INGEST_ENABLED` のキルスイッチで止まる） |
| `make reprobe-rt-coverage` | RT 項目の充足度の判定が欠けている、否定された、または失効しかけている事業者を再調査する。運行時間帯にしか調査しないので、毎日午前の遅めの時間に予定する |
| `make ask-eval` | Ask の正解セットに保存されたシグネチャが、今の正規化とまだ一致するかを確かめる（データベース不要。pytest でも実行される） |
| `make prune-query-log` | 90 日より古い `ask_query_log` の行を削除（API も毎日実行） |
| `make prune-pipeline-runs` | 90 日より古い `pipeline_runs` の行を削除 |
| `make prune-admin-audit` | 400 日より古い `admin_audit` の行を削除（本番の `updates` の保存期間。API も毎日実行） |
| `make prune-personal-data` | 25 か月より古い利用回数とログイン履歴、期限切れのセッションを削除（API も毎日実行） |
| `make doctor` | 環境、ポート、データベース、ビルド済みの SPA を確かめる |
| `make hooks` | 必須の gitleaks pre-commit フックをインストール、確認 |
| `make verify-secrets` | git の全履歴を gitleaks でその場でスキャン |
| `make verify-secrets-all-branches` | HEAD だけでなく、すべてのブランチとタグを gitleaks でスキャン |
| `make geosql-up` | 任意の手元用 GeoSQL/Dekart（空間 SQL のツール）を起動 |
| `make geosql-down` | GeoSQL/Dekart を止める |
| `make oracle-tests` | Oracle のコレクターのシェルのテストを実行 |
| `make git-cleanup` | 手元の Git の古いものの片付けを下見する |
| `make git-cleanup-apply` | 手元の Git の安全な片付けを適用する |

手元のデータベースのデータを完全に消すには `docker compose down -v` を使います。これは破壊的な
操作で、通常のリセットの手順には含まれません。

## 設定

`.env.example` を写し、環境に必要なものだけを設定します。主なまとまり：

- `DATABASE_URL`、`CLICKHOUSE_*`：データベースへの接続。
- `GEMINI_API_KEY`、`OPENAI_API_KEY`、`CHAT_PROVIDERS`：Ask のプロバイダーの順番。
  `CHAT_PROVIDERS` に挙げたどのプロバイダーのキーもなくても API は起動しますが、LLM を使う機能は
  オフになり、`/api/config` は `llm_enabled: false` を報告します。
- `CRON_SECRET`：内部のライブ取り込みのエンドポイントを守ります。
- `SESSION_SIGNING_KEY`：すべてのログイン方法（OAuth、または下の手元の管理者）に必要です。
  ログインが有効なのにこれが未設定か、公開されている開発用の既定値のままなら、起動を拒否します。
  `openssl rand -hex 32` で作ります。匿名だけのデプロイでは要りません。
- `GOOGLE_CLIENT_*`、`GITHUB_CLIENT_*`、`PUBLIC_BASE_URL`、`FRONTEND_BASE_URL`、
  `ADMIN_EMAILS`：任意の、OAuth による管理者のログイン。4 つのクライアントの変数は、すべて
  設定するか、どれも設定しないかのどちらかです。一部だけなら起動を拒否します。ログインは管理者
  専用です。SSO で新しい管理者を作る方法は `ADMIN_EMAILS` だけで、それ以外のアカウントは
  拒否されます。
- `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`：非常用の手元の管理者アカウント。両方が
  設定されている場合だけ作られます（起動のたびに作り直されます）。OAuth の有無にかかわらず
  `SESSION_SIGNING_KEY` も必要です。ローテーションは `.env` を書き換えて再起動することで、OAuth
  のクライアントシークレットのローテーションと同じ考え方です。`DEFAULT_ADMIN_USERNAME` を、実際に
  使われている SSO ユーザーのメールアドレスにしないでください。すでに OAuth と結び付いた実在の
  アカウントのメールアドレスは昇格させないので、衝突してもエラーを記録するだけで、そのアカウント
  には触れません。
- `OPS_STATUS_REPO`：管理画面の状態ボードの `github` コレクターが読む git のチェックアウト。組み込み
  の既定のパスと異なる場合に設定します。そのパスがないホストで未設定のままだと、ボードの `github`
  タイルは実際の状態ではなく `unknown` を示します。
- `OBJECT_STORE_*`：R2 のバケットとその認証情報。`make catch-up-from-r2` や `make sync-r2` など、
  アーカイブを読み書きするすべてのコマンドが使います。
- `COLLECTOR_DATA_DIR`、`AGENCY_IDS`：コレクターの事業者ごとのデータのディレクトリ
  （[インストールと更新](ops-monitoring-deploy.ja.md#インストールと更新)）と、そこで
  `make fetch` と `make fetch-ingest` が順に処理する事業者（空白区切りの ID）。`AGENCY_IDS` が
  未設定なら、フィードの URL がある `agencies.csv` のすべての行を順に処理します。

### 機能のキルスイッチ

各キーは、管理画面の機能フラグのページから上書きできます。解決とキャッシュの規則は
`pipeline/flags.py` が持ちます。「既定」は、上書きも環境変数も設定されていないときの値です。

| キー | 環境変数 | 既定 |
| --- | --- | --- |
| `ask_router_enabled` | `ASK_ROUTER_ENABLED` | オン |
| `ask_llm_enabled` | `ASK_LLM_ENABLED` | オン |
| `ask_followup_enabled` | `ASK_FOLLOWUP_ENABLED` | オフ |
| `ask_history_enabled` | `ASK_HISTORY_ENABLED` | オン |
| `ask_intent_cache_enabled` | `ASK_INTENT_CACHE_ENABLED` | オフ |
| `ask_query_log_enabled` | `ASK_QUERY_LOG_ENABLED` | オン |
| `weather_ingest_enabled` | `WEATHER_INGEST_ENABLED` | オフ |
| `openapi_docs_enabled` | `OPENAPI_DOCS_ENABLED` | オフ |
| `perf_debug_enabled` | `PERF_DEBUG_ENABLED` | オフ |
| `ml_forecast` | `ML_FORECAST_ENABLED` | オフ |
| `updates_prune_enabled` | `UPDATES_PRUNE_ENABLED` | オフ |
| `scheduled_delivery_enabled` | `SCHEDULED_DELIVERY_ENABLED` | オフ |

- `weather_ingest_enabled` は、気象の取り込みと、「要因」画面の雨のパネルの両方を切り替えます。
  オフなら、パネルは表示されず、`/weather_delay` も要求されません。
- `openapi_docs_enabled` は `/docs`、`/redoc`、`/openapi.json` を切り替えます。`.env.example` は
  手元の開発のためにこれをオンにしています。
- `ml_forecast` をオンにすると、`GET /api/{agency_id}/forecast/heatmap` と `/forecast/overview`
  は、`agg_route_forecast_ml` にある ML モデルの新しい予測でセルを埋め、`source: "ml"` の印を
  付けます。オフなら、すべてのセルが過去の実績に基づく基準値です。
- `updates_prune_enabled` をオンにすると、`gtfs_pipeline.py prune-updates` が保存期間を過ぎた
  ClickHouse の `updates` の月を削除します。何を削除し、どうオンにするかは、
  `docs/ops-monitoring-deploy.ja.md` の保存期間の表にあります。
- `scheduled_delivery_enabled` をオンにすると、`gtfs_pipeline.py digest --to slack|email` と
  `deliver-council-report` が日次のダイジェストと月次の協議会レポートを送ります。オフなら、
  何も送らず、何も記録しません。読者には購読に使うアカウントがないので、配信先はデプロイ自身の
  Slack チャンネルとアドレスの一覧です。設定は `docs/deploy-standalone.md`
  （「11. ダイジェストと月次レポートを配信する」）にあります。

### ログインと匿名モード

読者向けのすべてのページは、SSO を設定しているかどうかにかかわらず、ログインせずに使えます。
`POST /api/{agency_id}/delays/refresh` も同じで、呼び出し元ごとの回数制限（アドレスごと、
ログインしていればアカウントごと）と、事業者ごとの待ち時間のもとで動きます。管理のルートには
管理者のセッションが、アカウントのルート（`/api/me/*`、保存した会話）にはログインした呼び出し元が
必要です。OAuth の変数をすべて未設定のままにすると SSO のログインはオフになり、ログインできるのは
非常用のアカウントだけです。それも、そのアカウントと `SESSION_SIGNING_KEY` が設定されている場合
だけです。どちらもなければ、アプリは匿名だけのモードで動きます。`.env`、API キー、OAuth の
シークレット、データベースのパスワード、秘密鍵はコミットしないでください。

### シークレットのスキャン

`make bootstrap` は、必須の gitleaks pre-commit フック（`.pre-commit-config.yaml` を参照）を
インストールします。このフックは、各コミットが作られる前にステージされた内容をスキャンします。
フックをインストールできなければ、bootstrap は失敗します。クリーンなチェックアウト、新しい
マシン、VPS のクローンの後には、`make hooks` を単独で実行し直します。同じクローンの worktree は
1 つの `.git/hooks` ディレクトリを共有するので、1 回の実行ですべてに効きます。`make doctor` は、
フックが今インストールされているかを報告します。`make verify-secrets` は、同じスキャナーを git の
全履歴にその場で走らせます。CI の `secrets-scan.yml` は、すべてのプルリクエストと `main` への
プッシュでもう一度それを走らせ、フックなしで作られたコミットの最後の守りになります。

## GeoSQL / Dekart

`make geosql-up` は、探索的な空間 SQL のための手元の [Dekart](https://dekart.xyz/) を起動します。
手元だけのもので、`check`/`test`/`serve` には決して組み込みません。`tools/geosql/bootstrap.sh`
は、追加する接続文字列を表示します。これは `DATABASE_URL` から作られ、読み取り専用のセッション
を使います。接続先は開発用の Postgres/PostGIS のデータベースなので、ほかの開発用データベースへの
アクセスと同じ読み取り専用の規則が当てはまります（`AGENTS.md` を参照）。`make geosql-down` で
止めます。
