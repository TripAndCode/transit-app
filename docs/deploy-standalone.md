# 自治体・研究室向けデプロイ手順: 1 台のマシンで動かす

[English](deploy-standalone.en.md) | 日本語

Docker が動く 1 台のマシンで、選んだバスのフィードについてアプリ全体が動きます。クラウドのアカウントも、オブジェクトストレージも、LLM のキーも要りません。閲覧者のアカウントも要りません。

## 必要なもの

- Docker（Compose プラグイン付き）と `git`。Linux、macOS、Windows（WSL）のいずれでも構いません。
- フィードと時刻表の URL への外向き HTTPS。外部からマシンへの接続は不要です。
- 事業者ごとに公開 URL を 2 つ: **GTFS-RT TripUpdates** フィードと **GTFS（GTFS-JP）静的 zip**。既知のフィードは [`feeds/`](../feeds/README.md) にあり、判定が `accept` の行は、その日付にプローブを通っています。行の `realtime_url` を手順 3 の `--feed-url` に、`static_url` を `--static-url` に使います。

## 1. クローンと設定

```bash
git clone https://github.com/TripAndCode/transit-app.git && cd transit-app
cp .env.example .env
```

`.env` はそのままでも動きます。必要なときだけ次の変数を編集します。

| 変数 | いつ |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`、`SESSION_SIGNING_KEY` | 管理者としてサインインするとき（手順 4）。3 つとも設定します（管理者の 2 行はコメントを外します）。キーは `openssl rand -hex 32` で作ります。 |
| `GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET`、`GITHUB_CLIENT_ID`、`GITHUB_CLIENT_SECRET`、`ADMIN_EMAILS`、`SESSION_SIGNING_KEY` | ローカル管理者の代わりに Google と GitHub でサインインする場合。クライアント用の 4 変数とキーがすべて必要で、`ADMIN_EMAILS` に管理者のメールアドレスを列挙します。列挙しないと、OAuth のサインインはすべて拒否されます。説明は `.env.example` にあります。 |
| `POLL_INTERVAL_SEC` | ポーリング間隔の秒数（既定 60）。 |
| `STANDALONE_PORT`、`PUBLIC_BASE_URL` | 8000 以外のホスト側ポートを使うとき（`127.0.0.1` のみ）。両方を設定します: `STANDALONE_PORT=9000`、`PUBLIC_BASE_URL=http://localhost:9000`。サインインは `PUBLIC_BASE_URL` が示すオリジンからのリクエストだけを受け付けます。 |
| `FORWARDED_HOPS` | アプリの前にあるリバースプロキシの段数（既定 0）。「自動化されていないこと」を参照してください。 |
| `POSTGRES_PASSWORD`、`CLICKHOUSE_PASSWORD` | Docker ネットワークに他者が届く場合は `transit` から変更します。データベースは作成時のパスワードを保持するため、初回起動の前に設定します。 |

Oracle、R2、天気、LLM の設定は無視して構いません。`GEMINI_API_KEY` と `OPENAI_API_KEY` は空のままにします。その場合、Ask ページのモデルによる回答だけが無効になり、ほかは動きます。

## 2. 起動

空の状態ではなく既存の R2 アーカイブの履歴から始める場合は、この節と次の節の代わりに 9 節に従います。

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

`app poller` を指定すると、スタンドアロン用の構成だけが起動します。専用の Postgres と ClickHouse（ホストのポートなし、専用ボリューム）、スキーマ更新のステップ、アプリ、ポーラーです。`--profile standalone up` だけにしないでください。開発用の 2 つのデータベースまで起動します。初回のビルドには数分かかります。完了したら `PUBLIC_BASE_URL` が示す URL（既定は <http://localhost:8000>）を開きます。ページは表示されますが、事業者はまだ登録されていません。

`GIT_SHA` は、チェックアウトしているコミットをイメージに書き込みます。スキーマ更新のステップがそれをリリースとして記録し、管理画面の Ops ページが、そのコミット以降に `main` へ入った変更へのリンクと一緒に表示します。付けずにビルドすると、コミット不明のリリースとして記録されます。

## 3. 事業者を追加する

```bash
docker compose --profile standalone exec app python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

先に `--dry-run` を付けると、判定だけを表示して何も書き込みません。このコマンドは時刻表をダウンロードし、フィードを 120 秒間（`--probe-seconds`）ポーリングして、フィードの StopTimeUpdate が `(trip_id, stop_sequence)` で時刻表に結合できるかを確認します。URL は `&` を含むことが多いので、引用符を付けたままにします。

出力の末尾を読みます。成功すると `verdict: accept`、事業者名、`agency_id` が表示され、時刻表の読み込みまで済んでいます。`accept` と `accept_empty` 以外の判定では何も追加されません。

| 判定 | 意味と対処 |
| --- | --- |
| `accept` | StopTimeUpdate の 80% 以上が結合しました。`static_join` で追加されます。 |
| `accept_empty` | `--accept-empty` を付けたときだけ: プローブ中にフィードが何も送りませんでした（運行時間外など）。未検証のまま追加されます。 |
| `name_required` | `agency.txt` に複数の事業者があるか名前がありません。`--name "..."` を付けて再実行します。 |
| `feed_taken` | そのフィード URL はすでに事業者として登録されています。 |
| `url_rejected` | URL が http(s) ではない、プライベートアドレスを指している、またはホスト名を解決できません。 |
| `static_unavailable`、`static_unreadable`、`static_incomplete` | zip をダウンロードできない、読めない、または `trips.txt`・`stops.txt`・`stop_times.txt` の行がありません。 |
| `feed_unreachable`、`not_a_feed`、`empty` | フィードが応答しない、GTFS-RT ではない、またはエンティティがありません。運行時間中に再実行します。 |
| `no_trip_updates`、`no_trip_ids`、`no_stop_time_updates` | TripUpdate がない、または `trip_id` や停車時刻がありません。 |
| `stop_id_only` | StopTimeUpdate が停留所を示すだけで `stop_sequence` がなく、結合できません。 |
| `low_join` | 結合したのが 80% 未満です。時刻表とフィードが食い違っています。出力に一致しなかった例が示されます。 |

判定のあとに具体的な理由が出力されます。拒否では何も書き込まれず、ポーラーが再試行することもありません。原因を直してから、もう一度コマンドを実行します。`--dry-run` を付けた場合は、付けずに再実行すると事業者が追加されます。保存先が読み込みを受け付けられないために何も追加されなかった、と出力された場合は、`docker compose --profile standalone logs migrate` を確認してから、コマンドをもう一度実行します。事業者は追加されたが時刻表を読み込めなかった、と出力された場合は、`docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static --agency-id <id>` を実行します。

列を自分で指定したい場合（別の戦略、`trip_id_pattern`、固定の `agency_id`）は、`agencies.csv` と同じ列の CSV を書き、`docker compose --profile standalone cp my_agency.csv app:/tmp/my_agency.csv` でコピーしてから、上の `add_agency` と同じ要領で `seed_agencies /tmp/my_agency.csv` と `refresh-static` を実行します。この方法ではプローブを行いません。

## 4. 管理者としてサインインする

閲覧にサインインは要りません。管理者は `/login` から管理ページ（Agencies ページで戦略を編集できます）に入ります。ローカル管理者を使うには、`.env` に `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD` と本物の `SESSION_SIGNING_KEY` を設定し（3 つとも必要です。キーがないとアプリは起動を拒否し、理由は `docker compose --profile standalone logs app` に出ます）、`docker compose --profile standalone up -d app` を実行します。Google や GitHub を使う方法は `.env.example` に説明があります。

## 5. データはいつ出るか

ポーラーはサイクルごとに事業者の一覧を読むので、追加から 1 分ほどで拾われます。「ライブ」画面（ライブの遅延）には、`add_agency` から数分以内にその日の便が表示されます。

「概況」（Pulse）と「レポート」は日次の集計を読むため、その日が終わってから表示されます。最初のポーリングの後に迎える最初の JST 0 時を過ぎるまでは、データが 0 件のままです。これは異常ではありません。その後、UTC の日が終わると、アーカイブがその日を置き換えます。運行時間外のフィードは、最初の便が走るまで表示するものがありません。

進み具合は `docker compose --profile standalone logs -f poller` で確認できます。

事業者が GTFS-RT の運行情報（Service Alerts）を配信している場合は、管理者が Agencies ページ（4 節）でその URL を事業者の「運行情報URL」に入力できます。ポーラーが 5 分ごとに読み込み、推移グラフに運行情報として表示します。運行情報の取得に失敗してもログに残るだけで、便の取得には影響しません。

## 6. バックアップ

`scripts/standalone_backup.sh` は、スタックを動かしたまま 2 つのデータベースをバックアップします。Postgres は `pg_dump` で、ClickHouse はそれ自身の `BACKUP` で取ります。実行のたびに `BACKUP_DIR` の下に UTC 時刻を名前にしたディレクトリを作り、新しいものから `BACKUP_KEEP` 個を残します。ホストの crontab（`crontab -e`）から毎晩実行します。

```cron
15 3 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin scripts/standalone_backup.sh >>"$HOME/transit-backup.log" 2>&1
```

cron の `PATH` には Docker が入っていないことがあるので、`PATH=` には `command -v docker` が表示するディレクトリを含めてください。

スクリプトは `BACKUP_DIR`、`BACKUP_KEEP`、`BACKUP_PING_URL` を環境変数から、なければ `.env` から読みます。`BACKUP_STORE_*` は `.env` 自体に書いてください。アップロードは `.env` だけを読むコンテナの中で実行されます。`.env` では値を引用符で囲まずに書きます。

| 設定 | 役割 |
| --- | --- |
| `BACKUP_DIR` | バックアップの置き場所。絶対パスか `~/` で始まるパスで書きます。既定は `~/transit-backup`。コミットやイメージのビルドに紛れ込まないよう、チェックアウトの外に置きます。 |
| `BACKUP_KEEP` | このマシンに残す完全なバックアップの数。既定は 7。クラッシュや停電で途中で止まった実行が残した不完全なディレクトリは数えず、残すものすべてより古くなった時点で削除します。 |
| `BACKUP_PING_URL` | 期間 1 日、猶予 2 時間の [healthchecks.io](https://healthchecks.io) 形式のチェック。バックアップが終わると ping し、失敗すると `<URL>/fail` に ping するので、失敗した夜や実行されなかった夜は通知されます。 |
| `BACKUP_STORE_ENDPOINT`、`BACKUP_STORE_BUCKET`、`BACKUP_STORE_ACCESS_KEY_ID`、`BACKUP_STORE_SECRET_ACCESS_KEY` | 各バックアップを Cloudflare R2 などの S3 互換ストレージの `<BACKUP_STORE_PREFIX>/<時刻>/` にもアップロードします（プレフィックスの既定は `backups`）。キーにはそのバケットへの書き込み権限が要ります。古いバックアップは、バケット自身のライフサイクルルールで削除するよう設定してください。アップロードに失敗してもローカルのコピーは残り、`/fail` に ping します。 |

ClickHouse はバックアップをいったん自身のボリュームに書き、スクリプトがそれを外へコピーします。そのため実行中は、そのディスクにバックアップ 1 つ分の空きが要ります。

各バックアップは 2 つのデータベースの全体を含むので、履歴とともに大きくなります。アーカイブのボリューム（生のポーリング結果）は含みません。取り込み済みの内容は ClickHouse が持っています。アーカイブも残したいとき、またはマシン全体をコピーするときは、スタックを止めて 3 つのボリュームをコピーします。

```bash
B=${BACKUP_DIR:-$HOME/transit-backup}
P=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' $(docker compose --profile standalone ps -a -q standalone-db))
docker compose --profile standalone stop app poller standalone-clickhouse standalone-db
mkdir -p "$B"
for v in $(docker volume ls -q --filter label=com.docker.compose.project=$P --filter name=standalone_); do
  docker run --rm -v "$v":/data:ro -v "$B":/backup alpine tar czf "/backup/$v.tgz" -C /data .
done
docker compose --profile standalone up -d app poller
```

`P` はこのチェックアウトの Compose プロジェクトなので、ループが触れるのはその 3 つのボリュームだけです。停止中のポーラーは何も記録しません。短い停止は、その長さの欠測になります。アーカイブのボリュームは削除されず、事業者ごと・日ごとに tarball 1 つずつ増えます。

### 復元

バックアップは空のデータベースにだけ復元できます。新しいマシンか、このチェックアウトの standalone ボリュームを削除した後です。どちらかのデータベースにすでにテーブルがあるとスクリプトは拒否するので、データを上書きすることはありません。チェックアウトで次を実行します。

```bash
scripts/standalone_restore.sh ~/transit-backup/20260101T031500Z
docker compose --profile standalone up -d app poller
```

スクリプトは 2 つのデータベースだけを起動し、両方を復元します。続く `up` がスキーマ更新のステップを実行してバックアップより新しいマイグレーションを適用し、アプリとポーラーを起動します。バケットから復元するときは、まず `<プレフィックス>/<時刻>/` のフォルダ 1 つを、ストレージ事業者のツールでローカルのディレクトリにダウンロードしてください。バックアップから復元までの間のポーリング結果は欠けます。

復元が途中で失敗すると Postgres にはすでにバックアップが入っていることがあり、スクリプトは再実行を拒否します。アーカイブは残したまま 2 つのデータベースのボリュームを削除し、もう一度実行してください。

```bash
P=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' $(docker compose --profile standalone ps -a -q standalone-db))
docker compose --profile standalone down
docker volume rm "${P}_standalone_pgdata" "${P}_standalone_chdata"
```

## 7. アップグレード

```bash
git pull
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

アプリとポーラーが再起動する前にスキーマ更新のステップ（`gtfs_pipeline.py schema-up`）が走るので、マイグレーションは自動で適用されます。すでに古い履歴を捨てたデータベースで、保存済みのデータを削除するマイグレーションがあると、スキーマ更新のステップが拒否します。`up` が失敗を報告し、`app` はそのステップを待つので起動しません。理由は `docker compose --profile standalone logs migrate` で読めます。バックアップを取ったうえで、そのマイグレーションのバージョンを `.env` の `MIGRATE_ALLOW_DESTRUCTIVE_UP` に書き、`up` をもう一度実行します。

1 回ごとの変更を小さく保つため、アップグレードは 2 週間に 1 回ほど行い、必要な修正があればそれより早く行います。毎回、その前にスキーマが変わるかどうかを確認します:

```bash
git fetch
git diff --stat HEAD origin/main -- db/
```

ファイルが表示された場合は、`scripts/standalone_backup.sh`（6 節）を実行し、そのバックアップでアップグレードをリハーサルしてから、ここで実行します。別のディレクトリにある 2 つ目のチェックアウトは独立した Compose プロジェクトになり、専用のボリュームを持ちます。両方のデータベースをもう 1 組置けるだけのディスクが必要です:

```bash
git clone https://github.com/TripAndCode/transit-app.git ~/transit-rehearsal && cd ~/transit-rehearsal
cp /path/to/transit-app/.env .env
```

コピーした `.env` で `STANDALONE_PORT=9000` と `PUBLIC_BASE_URL=http://localhost:9000` を設定し、`COMPOSE_PROJECT_NAME` の行があれば消します。残っていると、コピーがこのチェックアウトと同じプロジェクトになります。最新のバックアップを復元し、アプリだけを起動します。ポーラーは起動しません:

```bash
scripts/standalone_restore.sh ~/transit-backup/<最新>
docker compose --profile standalone up -d --build app
docker compose --profile standalone logs migrate
```

スキーマ更新のステップが成功し、<http://localhost:9000> に履歴が表示されたら、このチェックアウトをアップグレードします。その後、`~/transit-rehearsal` でだけ `docker compose --profile standalone down -v` を実行してそのチェックアウトのボリュームを削除し、ディレクトリも削除します。このチェックアウトで同じコマンドを実行すると、データが消えます。

## 8. 日次のステップを監視する

ポーラーは日次のステップの結果を [healthchecks.io](https://healthchecks.io) のチェック（同じ形式の ping を受け付ける他のサービスでも構いません）に報告できます。このステップは終わった日を履歴とレポートに移すので、止まるとレポートが進まなくなります。

1. 期間（Period）1 日、猶予（Grace）2 時間のチェックを作ります。
2. その ping URL を `.env` に `POLLER_PING_URL=<URL>` と書き、ポーラーを再起動します: `docker compose --profile standalone up -d poller`。
3. ポーラーは最初のポーリングの直後にステップを 1 回実行し、それがどのステージも失敗せずに終わるとチェックに ping が記録されます。最初のポーリングで何も保存されなかったとき（機関がまだない、またはすべてのフィードが失敗した）はステップを実行せず、次の UTC 0 時の後に最初のステップが走ります。届かない場合は、ポーラーのログに理由（失敗したステージ、または送れなかった ping）が出ます。URL はログに出ません。

ポーラーは、どのステージも失敗せずにステップが終わるたびに URL に ping します。通常は JST 0 時の後と UTC 0 時（JST 9 時）の後の 1 日 2 回です。あるステージが再試行（約 2 時間分）をすべて失敗すると `<URL>/fail` に ping し、チェックはすぐに通知します。analyze が終わってもその機関の集計が最新の締まった日に追いついていない場合も、analyze の失敗として扱います。時刻表が読み込まれていない機関は ingest をスキップし、これは再試行では直らないので、そのステップはすぐに `<URL>/fail` に ping します。`refresh-static`（3 節）で時刻表を読み込んでください。ポーラーが止まる、またはステップが終わらないと ping が途絶え、最後の ping から 26 時間後にチェックが通知します。失敗の後は、後日のステップがどのステージも失敗せずに終わると、チェックは正常に戻ります。

## 9. R2 アーカイブから始める

この節は、収集器がすでにフィードを R2 バケットに保存している運用者向けです（[deploy-railway.ja.md](deploy-railway.ja.md) の Oracle の収集器など）。それ以外の方は読み飛ばしてください。新しいデータベースを空から始めるのではなく、バケットにある直近の日々で埋めます。2 節と 3 節の代わりに、ポーラーを初めて起動する前に 1 回だけ行います。ポーラーは同じ日を自分のポーリングからも保存するので、そのあとでは日次のステップが同じ日をもう一度取り込んでしまいます。

1. バケットの設定を `.env` に書きます: `OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ACCESS_KEY_ID`、`OBJECT_STORE_SECRET_ACCESS_KEY`。読み取り専用のキーで足ります。
2. アプリだけを起動します: `GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app`。
3. 事業者を `seed_agencies`（3 節）で追加し、それぞれにバケットが保存に使っている `agency_id`（`rt/<agency_id>/`）を付けます。このプロジェクト自身のバケットなら、`agencies.csv` の行がそれです。`add_agency` も `refresh-static` も実行しないでください。追い上げは最初の日に有効だった時刻表を自分で読み込み、取り込みに時刻表を結合する事業者について、それより新しい時刻表がすでに読み込まれていると拒否します。
4. 計画を読みます。何も書き込みません:

   ```bash
   docker compose --profile standalone run --rm app python scripts/catch_up_from_r2.py --seed-days 7
   ```

   `--seed-days` は何日前（JST）から始めるかです。`--agency-id <id>` を付けると（繰り返し可）、その事業者だけに絞ります。計画は、バケットにアーカイブがない最初の日でその事業者を止めます。`--allow-gaps` を付けると、そうした日を飛ばします。
5. 同じコマンドに `--apply --analyze` を付けて実行します。データベース名（`transit`）の入力を求められます。コンテナ内にダウンロードし、各日をその日に有効だった時刻表と結合して取り込み、最後に集計を作ります。ダウンロードしたファイルは `--rm` によりコンテナごと消えます。計画が、ある事業者の時刻表は手で読み込むよう残すと示した場合（取り込みに時刻表を使わない事業者）は、ここでその事業者に `refresh-static --agency-id <id>` を実行します（3 節）。
6. `.env` から 4 つの設定を消します。このプロファイルでほかに読むものはなく、設定されている間はポーラーがログに警告を出します。そのうえでポーラーを起動します: `docker compose --profile standalone up -d app poller`。

最初の日は JST 9 時以降の分だけを持ちます。ポーラーを起動した日は、最初のポーリングより前の時間が欠けます。

## 10. サイトを外から監視する

`/health/ready` は、アプリが両方のデータベースに問い合わせできるときに 200 を返します。できないときは 503 を返し、失敗した方を示します:

```json
{"status": "unavailable", "postgres": "ok", "clickhouse": "down"}
```

各データベースの応答は 5 秒まで待つので、どちらかが固まっていてもこのエンドポイントは応答します。`/health` はアプリのプロセスが応答することしか示さず、`/api/config` は Postgres が止まっていても応答し続けるので、どちらもサイトが動いていることを示しません。

1. このマシンの外で動く HTTP の死活監視（ホスティングされたサービス、または別のホストからのチェック）を、リバースプロキシ経由で `https://<ホスト名>/health/ready` に向けます。
2. 1 分ごとにチェックし、5 分間失敗が続いたら通知するように設定します。チェックの間隔が長いと、通知もその分遅れます。

監視は別の場所で動くので、このマシン、そのネットワーク、リバースプロキシが止まったときにも通知します。これらはマシン上の何からも報告できません。

アプリは起動時にだけ ClickHouse に接続します。そのとき ClickHouse に届かなかった場合、ClickHouse が戻った後も、アプリを再起動するまで `/health/ready` と ClickHouse を読むページは失敗し続けます: `docker compose --profile standalone restart app`。

## 11. ダイジェストと月次レポートを配信する

サイトは、設定した Slack チャンネルとメールアドレスに 2 つのものを自分で送れます。受け取る人にアカウントは要らず、読者が自分で購読することもできません。誰が何を受け取るかは、このデプロイの設定です。

- **日次ダイジェスト**: 前日（日本時間）の事業者ごとの遅延、自身の過去より悪化した路線、各フィードの健全性を、Slack チャンネルの Incoming Webhook、メールの宛先、またはその両方に送ります。各数値には、その元になった停留所イベントの数を付けます。本文の最後には、対象日、遅延の定義、算出方法のバージョンを書きます。路線名や事業者名などフィードの文字列が、Slack のワークスペース全体に通知することはありません。
- **月次の協議会向けレポート**: 前の暦月の各事業者の協議会向けサマリーを、レポートの書き出しメニューで作るのと同じ Excel ファイルで、メールの宛先に送ります。レポートは先にスナップショットとして固定するので（[snapshots.md](features/snapshots.md)）、メールにはスナップショット ID と算出方法のバージョンが書かれ、ファイルにも定義シートと一緒にその 2 つが入ります。後で再集計しても、数値はスナップショットのリンクと同じままです。スナップショットは管理画面のスナップショット一覧に、作成者なしの `月次配信 <YYYY-MM>`（英語では `Monthly delivery`）として表示されます。`PUBLIC_BASE_URL` が `https://` のアドレスのときは、メールにそのリンクが入ります。協議会向けレポートは凍結した機能で、動き続けますが、新しい機能は加えません（[audience.md](features/audience.md#frozen-features)）。

1. 使うチャンネルの設定を `.env` に、引用符なしで書きます:

   | 設定 | 内容 |
   | --- | --- |
   | `DELIVERY_SLACK_WEBHOOK_URL` | Slack の Incoming Webhook。`https://hooks.slack.com/...` だけを受け付けます。URL はそのチャンネルの認証情報です。 |
   | `DELIVERY_SMTP_HOST`、`DELIVERY_SMTP_PORT` | メールサーバー。ポートの既定は 587、`ssl` では 465 です。 |
   | `DELIVERY_SMTP_SECURITY` | `starttls`（既定）または `ssl`。暗号化せずに送ることはありません。STARTTLS に対応しないサーバーへの送信は失敗になります。 |
   | `DELIVERY_SMTP_USERNAME`、`DELIVERY_SMTP_PASSWORD` | メールのアカウント。両方を設定するか、どちらも設定しません。 |
   | `DELIVERY_SMTP_FROM` | 送信元アドレス。各メールの To ヘッダーにはこのアドレスだけを書き、宛先はエンベロープだけで渡すので、受信者どうしには互いのアドレスが見えません。 |
   | `DELIVERY_DIGEST_EMAIL_TO`、`DELIVERY_COUNCIL_EMAIL_TO` | ダイジェストと協議会向けレポートの宛先。カンマ区切りです。 |

2. 設定を読み込ませるため、アプリのコンテナを作り直します: `docker compose --profile standalone up -d app`。
3. 配信をオンにします。管理画面のフラグで `scheduled_delivery_enabled` をオンにするか、`.env` に `SCHEDULED_DELIVERY_ENABLED=true` と書いてから手順 2 をもう一度行います。オフの間は何も送らず、何も記録せず、コマンドはそのことをログに出します。`--to` を付けない `digest` は、オフでもダイジェストを表示します。
4. 設定を確かめるため、一度手で送ります:

   ```bash
   docker compose --profile standalone exec app python gtfs_pipeline.py digest --to email
   docker compose --profile standalone exec app python gtfs_pipeline.py deliver-council-report
   ```

   `--to` には `stdout`、`slack`、`email` を指定でき、繰り返せます。`--final` はその日の最後の実行を示します（後述）。`deliver-council-report` は `--month YYYY-MM`、`--locale en`、`--agency-id <id>`（繰り返し可）を受け付けます。既定では全事業者を日本語で送ります。
5. [`deploy/standalone/delivery.crontab`](../deploy/standalone/delivery.crontab) の各行を、このチェックアウトのパスにしてホストの crontab（`crontab -e`）に加えます。`--to` には設定したチャンネルだけを残します。ダイジェストは 10:00 と、`--final` を付けて 13:00 と 14:00 に、レポートの行は 10:15 と 13:15 に動きます。ホストの時計が日本時間でも UTC でも、どの実行もポーラーの 9:00（日本時間）のステップの後、日本時間の 0 時より前に入るので、同じ日の実行はすべて同じ日を対象にします。

コマンドを何回実行しても、各メッセージは各チャンネルに、1 日に 1 回（ダイジェスト、言語ごと）または 1 か月・1 事業者に 1 回（レポート、言語ごと）だけ送られます。`delivery_log` テーブルが、各チャンネルが受け付けたものを記録します。実行は記録にないものだけを送るので、その日 2 回目の実行は、1 回目が送れなかったものだけを送ります。送ったものは二度と送らないので、期間が確定するまでは何も送りません:

ある事業者のある日は、その日の観測をアーカイブから読んだ時点で確定します。ポーラーは各日をまず日本時間 0 時にリアルタイム取得から集計し、9:00 のステップでアーカイブに置き換えます。配信はこれを各日の取得元の件数（`agg_feed_health`）から読みます。管理画面の運用ページがリアルタイム取得の日を示すのと同じ記録です。

- **ダイジェスト**は、対象日が日本時間で終わるまで送りません。その日の最初の実行（10:00）は、その日を記録したすべての事業者がアーカイブから読まれた時点で送ります。その日を記録していない事業者（止まったフィードや運行のない日）は「データなし」と示し、集計が取り込んだデータに遅れていない限り送信を止めません。確定するまでは、指定があればダイジェストを表示しますが、送らず記録もせず、理由をログに出して 75（`EX_TEMPFAIL`）で終了します。どの事業者もまだその日を記録していない日も、`--final` の実行まで待ちます。その日の後の実行（`--final`、13:00 と 14:00）は、ある分を送ります。まだリアルタイム取得から読んでいる事業者はその欄で暫定値と示し、数値のない事業者は「データなし」、集計が遅れている事業者は確定前と示します。そのため、止まったフィードはダイジェストを止めず、ダイジェストの中で知らされます。14:00 の実行は、13:00 が送れなかったものだけを送ります。前日の運行日が終わっていない日本時間 4 時より前の実行は、`--final` でも拒否します。送れなかった日は `digest --day YYYY-MM-DD --final --to slack --to email` で手で送ります。
- **協議会向けレポート**は、終わった月だけが対象です。`--month` に今月を指定すると拒否します。各事業者のレポートは、その月の最終日がアーカイブから読まれてから固定して送ります。その事業者が最終日を記録していないときは、翌日がアーカイブから読まれていることを代わりの条件にします。それまではその事業者を飛ばしてログに出し、実行は 75 で終了します。翌月 7 日からは、その時点の内容で送ります。そのため、アーカイブに届かないデプロイでもレポートは届きます。その場合、リアルタイム取得のみの日を、メール本文に暫定値として列挙します。レポートの行は毎月 2 日から動くので、ふつうは最初の実行で月が確定しています。その月の観測がない事業者にはレポートを送らず、失敗とも扱いません。

レポートの実行は前の月を対象にします。翌月に入っても送られていない月（観測がない、確定していない、または失敗した月）は、`deliver-council-report --month YYYY-MM` で手で送るしかありません。その実行は、その月にすでに固定したスナップショットがあれば、それを使います。月の途中でフィードが止まった事業者は、7 日まで毎回飛ばしたとログに出し、75 で終了します。その後は、リアルタイム取得の日を暫定値と示して送ります。その月にまったく観測のない事業者にはレポートを送りません。

失敗したチャンネルは、その理由（サーバーのステータスコードかエラーの種類。URL、アドレス、パスワードは出しません）とともにログに出ます。ほかのチャンネルには送り、コマンドは 1 で終了し、次の実行が失敗したチャンネルにもう一度送ります。1 は送信やレポート作成の失敗だけに使い、75 は期間の確定を待っていることだけを示します。メールサーバーが一部の宛先だけを拒否した場合、メッセージはほかの宛先に届いているので、拒否した数をログに出し、再送はしません。二重に送るのは、チャンネルが受け付けた後、記録する前に実行が止まった場合だけです。ある期間を意図して送り直すときは、その行を削除します:

```bash
docker compose --profile standalone exec standalone-db psql -U transit transit \
  -c "DELETE FROM delivery_log WHERE kind = 'digest' AND period = '2026-12-04'"
```

## 自動化されていないこと

- 事業者が再公開した時刻表: `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static` を再実行します。
- フルデプロイの定期ジョブが行う天気と予測の処理。
- アーカイブの tarball をマシンの外へコピーすること、およびアーカイブの整理。
- TLS と公開ホスト名: アプリは `127.0.0.1` だけで待ち受けます。自前のリバースプロキシを前段に置き、`.env` の `PUBLIC_BASE_URL` をその公開アドレスに、`FORWARDED_HOPS` をプロキシの段数に設定してください。

## トラブルシューティング

- `docker compose --profile standalone ps -a` で `app` と `poller` が動いているか、再起動を繰り返していないかを確認できます。
- `app` や `poller` が再起動を繰り返す、または起動しない場合は、`docker compose --profile standalone logs app`（または `poller`）を読みます。`SESSION_SIGNING_KEY` がない、または既定値のままだと、ここに出ます。
- 取り込みが遅れた場合、ポーラーのログに各回が読む tarball が出ます。事業者のアーカイブ全体を手で取り込むには、`docker compose --profile standalone exec poller python gtfs_pipeline.py ingest /app/archive/<id>/rt --agency-id <id>` を実行します。
