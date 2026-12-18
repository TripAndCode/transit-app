# 自治体・研究室向けデプロイ手順: 1 台のマシンで動かす

[English](deploy-standalone.en.md) | 日本語

Docker が動くマシン 1 台で、選んだフィードについてアプリ全体を動かします。Compose の `standalone` プロファイルを使い、クラウドのアカウントも LLM のキーも要りません。

必要なもの: Docker（Compose プラグイン付き）、`git`、外向き HTTPS、事業者ごとに公開 URL 2 つ。**GTFS-RT TripUpdates** のフィードと、**GTFS（GTFS-JP）の静的 zip** です。既知のフィードは [`feeds/`](../feeds/README.md) にあります。判定が `accept` の行の `realtime_url` と `static_url` を、手順 3 の `--feed-url` と `--static-url` に使います。

## 1. クローンと設定

```bash
git clone https://github.com/TripAndCode/transit-app.git && cd transit-app
cp .env.example .env
```

必要なときだけ、次を設定します。

| 変数 | 設定するとき |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`、`SESSION_SIGNING_KEY` | ローカル管理者でログインするとき（手順 4）。3 つとも設定します。キーは `openssl rand -hex 32` で作ります。 |
| `GOOGLE_*`、`GITHUB_*`、`ADMIN_EMAILS` | SSO でログインするとき。変数は[運用](operations.ja.md#設定)にあります。`ADMIN_EMAILS` が空だと、ログインはすべて拒否されます。 |
| `POLL_INTERVAL_SEC` | ポーリング間隔を変えるとき。既定は 60 秒です。 |
| `STANDALONE_PORT`、`PUBLIC_BASE_URL` | ポートを 8000 から変えるとき。両方をそろえます。`127.0.0.1` だけで待ち受けます。 |
| `FORWARDED_HOPS` | 前にリバースプロキシを置くとき。プロキシの段数です。既定は 0 です。 |
| `POSTGRES_PASSWORD`、`CLICKHOUSE_PASSWORD` | ほかの人が Docker ネットワークに届くとき。初回起動前に変えます。 |

## 2. 起動

既存の R2 アーカイブの履歴から始めるときは、2 節と 3 節の代わりに 9 節を使います。

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

`app poller` を付けないと開発用のデータベースまで起動します。その後 `PUBLIC_BASE_URL`（既定は <http://localhost:8000>）を開きます。

## 3. 事業者を追加する

```bash
docker compose --profile standalone exec app python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

先に `--dry-run` で判定だけを見ます。コマンドは時刻表をダウンロードし、フィードを 120 秒間ポーリングし、StopTimeUpdate が `(trip_id, stop_sequence)` で時刻表と結合できるかを確かめます。`accept` と `accept_empty` 以外では何も追加されません。直してやり直します。

| 判定 | 意味と対処 |
| --- | --- |
| `accept` | StopTimeUpdate の 80% 以上が結合しました。追加されます。 |
| `accept_empty` | `--accept-empty` を付けたときだけ。プローブ中に何も届かなくても（運行時間外など）追加します。 |
| `name_required` | `agency.txt` に事業者が複数あるか名前がありません。`--name "..."` を付けます。 |
| `feed_taken` | そのフィードはすでに登録されています。 |
| `url_rejected` | URL が http(s) でない、プライベートアドレス、または名前を解決できません。 |
| `static_unavailable` | zip をダウンロードできません。 |
| `static_unreadable` | zip を読めません。 |
| `static_incomplete` | `trips.txt`・`stops.txt`・`stop_times.txt` に行がありません。 |
| `feed_unreachable` | フィードが応答しません。 |
| `not_a_feed` | GTFS-RT ではありません。 |
| `empty` | エンティティがありません。運行時間中に再試行します。 |
| `no_trip_updates` | TripUpdate がありません。 |
| `no_trip_ids` | `trip_id` がありません。 |
| `no_stop_time_updates` | 停車時刻がありません。 |
| `stop_id_only` | `stop_sequence` がなく、結合できません。 |
| `low_join` | 結合が 80% 未満です。時刻表とフィードが合っていません。一致しなかった例が出力に出ます。 |

時刻表を読み込めなかったときは `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static --agency-id <id>` を実行します。CSV で登録するときは、`agencies.csv` と同じ列の CSV を書き、`docker compose --profile standalone cp my_agency.csv app:/tmp/my_agency.csv` でコンテナにコピーし、同じように `seed_agencies /tmp/my_agency.csv` と `refresh-static` を実行します。

## 4. 管理者としてログインする

管理画面には `/login` から入ります。`.env` に `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`、本物の `SESSION_SIGNING_KEY` を設定し、`docker compose --profile standalone up -d app` を実行します。キーがないとアプリは起動せず、理由は `logs app` に出ます。

## 5. データはいつ出るか

ポーラーは追加した事業者を 1 分ほどで拾い、「ライブ」画面には数分で便が出ます。概況とレポートは日次の集計を読むので、最初の JST 0 時までは 0 件です。進み具合は `docker compose --profile standalone logs -f poller` で見ます。

## 6. バックアップ

`scripts/standalone_backup.sh` は、スタックを止めずに Postgres（`pg_dump`）と ClickHouse（`BACKUP`）をバックアップします。実行のたびに `BACKUP_DIR` の下に UTC 時刻のディレクトリを作り、新しいものから `BACKUP_KEEP` 個を残します。ホストの crontab で毎晩実行します。

```cron
15 3 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin scripts/standalone_backup.sh >>"$HOME/transit-backup.log" 2>&1
```

cron の `PATH` には `command -v docker` が出すディレクトリを入れます。値は引用符で囲みません。

| 設定 | 役割 |
| --- | --- |
| `BACKUP_DIR` | 置き場所。絶対パスか `~/` 始まり。既定は `~/transit-backup`。チェックアウトの外に置きます。 |
| `BACKUP_KEEP` | 残す完全なバックアップの数。既定は 7。 |
| `BACKUP_PING_URL` | 期間 1 日、猶予 2 時間の [healthchecks.io](https://healthchecks.io) 形式のチェック。終わると ping し、失敗すると `<URL>/fail` に ping します。 |
| `BACKUP_STORE_ENDPOINT`、`_BUCKET`、`_ACCESS_KEY_ID`、`_SECRET_ACCESS_KEY` | S3 互換ストレージにもアップロードします（`BACKUP_STORE_PREFIX` の既定は `backups`）。古いものはバケットのライフサイクルルールで消します。 |

アーカイブのボリューム（生のポーリング結果）は含みません。ClickHouse はまず自分のボリュームに書くので、バックアップ 1 つ分の空きが要ります。

### 復元

復元できるのは空のデータベースだけです（新しいマシン、またはボリュームを消したあと）。テーブルがあるとスクリプトは止まります。

```bash
scripts/standalone_restore.sh ~/transit-backup/20260101T031500Z
docker compose --profile standalone up -d app poller
```

以降のポーリング結果は欠けます。途中で失敗してデータが残ったときは再実行を拒みます。`docker compose --profile standalone down` で止め、2 つのデータベースのボリューム（`docker volume ls` に出る `<プロジェクト>_standalone_pgdata` と `<プロジェクト>_standalone_chdata`。アーカイブは残す）を `docker volume rm` で消して再実行します。

## 7. アップグレード

```bash
git pull
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

アプリとポーラーが再起動する前に、スキーマ更新のステップ（`gtfs_pipeline.py schema-up`）がマイグレーションを適用します。古い履歴をすでに削除したデータベースでは、保存済みのデータを消すマイグレーションをこのステップが拒否し、`app` は起動しません。`docker compose --profile standalone logs migrate` で理由を読み、バックアップを取り、そのバージョンを `.env` の `MIGRATE_ALLOW_DESTRUCTIVE_UP` に書いて（複数ならカンマ区切り）、`up` をもう一度実行します。

先に `git fetch` して `git diff --stat HEAD origin/main -- db/` を見ます。スキーマが変わるときは、6 節のバックアップを別のチェックアウトに復元し、そこで `STANDALONE_PORT` と `PUBLIC_BASE_URL` を別のポートにし、`COMPOSE_PROJECT_NAME` の行があれば消して（残すとコピーがこのチェックアウトのプロジェクトになります）、ポーラーを起動せずにリハーサルします。終わったら、その中でだけ `docker compose --profile standalone down -v` を実行します。本物のチェックアウトで実行すると、本物のデータが消えます。

## 8. 日次のステップを監視する

日次のステップは、終わった日を履歴とレポートに移し、止まるとレポートが進みません。ポーラーは結果を [healthchecks.io](https://healthchecks.io) などに報告できます。期間 1 日、猶予 2 時間のチェックを作り、ping URL を `.env` に `POLLER_PING_URL=<URL>` と書いて、`docker compose --profile standalone up -d poller` で再起動します。

- 成功: どのステージも失敗せずに終わるたびに ping します。ふつうは 1 日 2 回です。
- 失敗: あるステージが約 2 時間の再試行を使い切るか、集計が追いつかないと、`<URL>/fail` に ping します。時刻表がない事業者は `refresh-static`（3 節）で読み込みます。
- 停止: ポーラーが止まると、最後の ping の 26 時間後に通知されます。

## 9. R2 アーカイブから始める

収集器がすでにフィードを R2 バケットに保存している運用者向けです（[deploy-railway.ja.md](deploy-railway.ja.md) を参照）。それ以外の方は読み飛ばします。ポーラーを初めて起動する前に 1 回だけ行います。起動後に行うと、日次のステップがその日を二重に取り込みます。

1. `.env` に `OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ACCESS_KEY_ID`、`OBJECT_STORE_SECRET_ACCESS_KEY`（読み取り専用のキーで足ります）を書きます。
2. アプリだけを起動します: `GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app`。
3. `seed_agencies`（[3 節](#3-事業者を追加する)）で事業者を追加します。`agency_id` は、バケットが使う `rt/<agency_id>/` と同じにします。このプロジェクトのバケットなら、引数なしの `seed_agencies` がイメージ内の `agencies.csv` を読み込みます。`add_agency` と `refresh-static` は実行しません。最初の日に有効な時刻表は、キャッチアップが自分で読み込みます。
4. 計画を読みます。

   ```bash
   docker compose --profile standalone run --rm app python scripts/catch_up_from_r2.py --seed-days 7
   ```

   規則は[運用](operations.ja.md#履歴)にあります。
5. 同じコマンドに `--apply --analyze` を付けて実行します。データベース名（`transit`）の入力を求められます。
6. `.env` から 4 つのバケット設定を消し、`docker compose --profile standalone up -d app poller` でポーラーを起動します。

最初の日には日本時間 09:00 以降の時間しかなく、ポーラーを起動した日には最初のポーリングより前の時間がありません。

## 10. サイトを外から監視する

`/health/ready` は、アプリが両方のデータベースに問い合わせできるときに 200、できないときに 503 を返します。マシンの外から `https://<ホスト名>/health/ready` を 1 分ごとにチェックし、5 分間失敗が続いたら通知します。内側からは停止を報告できないためです。アプリが ClickHouse に接続するのは起動時だけなので、そのとき届かなかった場合は `docker compose --profile standalone restart app` で直します。

## 11. ダイジェストと月次レポートを配信する

サイトは日次ダイジェスト（前日の遅延と悪化した系統。Slack かメール）と、月次の協議会向けレポート（Excel 添付のメール。[スナップショット](features/snapshots.ja.md)に固定してから送る）を送れます。協議会向けレポートは[凍結された機能](features/audience.ja.md#凍結された機能)で、新しい機能は加えません。

1. 使うチャンネルの設定を、引用符なしで `.env` に書きます。

   | 設定 | 内容 |
   | --- | --- |
   | `DELIVERY_SLACK_WEBHOOK_URL` | `https://hooks.slack.com/...` だけ。この URL は認証情報です。 |
   | `DELIVERY_SMTP_HOST`、`_PORT`、`_SECURITY`、`_USERNAME`、`_PASSWORD`、`_FROM` | メールサーバー。`_SECURITY` は `starttls`（既定、587）か `ssl`（465）。ユーザー名とパスワードは両方か、どちらもなしです。 |
   | `DELIVERY_DIGEST_EMAIL_TO`、`DELIVERY_COUNCIL_EMAIL_TO` | 宛先。カンマ区切りです。 |

2. `docker compose --profile standalone up -d app` でコンテナを作り直し、管理画面の機能フラグで `scheduled_delivery_enabled` をオンにします（`.env` の `SCHEDULED_DELIVERY_ENABLED=true` でも構いません）。オフの間は何も送りません。
3. 設定を確かめるため、一度手で送ります。`--to` は `stdout`、`slack`、`email` で、繰り返せます。

   ```bash
   docker compose --profile standalone exec app python gtfs_pipeline.py digest --to email
   docker compose --profile standalone exec app python gtfs_pipeline.py deliver-council-report
   ```

4. [`deploy/standalone/delivery.crontab`](../deploy/standalone/delivery.crontab) の各行を、このチェックアウトのパスに直してホストの crontab に加え、`--to` には設定したチャンネルだけを残します。

何度実行しても、各チャンネルへの送信はダイジェストなら 1 日 1 回、レポートなら 1 か月・1 事業者につき 1 回です。`delivery_log` テーブルが記録し、送り直すときはその行を消します。

期間が確定するまでは送りません。確定前の実行は、ログに理由を出して終了コード 75 で終わります。送れなかった日は `digest --day YYYY-MM-DD --final --to slack --to email` で、月は `deliver-council-report --month YYYY-MM` で手で送ります。失敗したチャンネルは理由をログに出し、ほかには送り、終了コード 1 で終わり、次の実行で送り直します。

## 自動化されていないこと

- 事業者が出し直した時刻表の読み込み: `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static` を実行します。
- アーカイブの tarball のコピーと整理。
- ClickHouse の `updates` から古い月を消すこと。有効にする手順は [ops-monitoring-deploy.ja.md](ops-monitoring-deploy.ja.md) にあります。
- TLS と公開ホスト名: 自前のリバースプロキシを前に置き、`PUBLIC_BASE_URL` と `FORWARDED_HOPS` を設定します。

## トラブルシューティング

- `docker compose --profile standalone ps -a` で、`app` と `poller` が動いているかを確かめます。
- 起動しないときは `docker compose --profile standalone logs app`（または `poller`）を読みます。`SESSION_SIGNING_KEY` がないときもここに出ます。
- 取り込みが遅れているときは、ポーラーのログに各回が読んだ tar ファイルが出ます。ある事業者のアーカイブ全体を手で取り込むには、`docker compose --profile standalone exec poller python gtfs_pipeline.py ingest /app/archive/<id>/rt --agency-id <id>` を実行します。
