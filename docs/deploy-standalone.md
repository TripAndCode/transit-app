# 自治体・研究室向けデプロイ手順: 1 台のマシンで動かす

[English](deploy-standalone.en.md) | 日本語

Docker が動くマシン 1 台で、選んだバスのフィードについてアプリ全体を動かす手順です。Compose の `standalone` プロファイルを使います。このプロジェクトの本番環境も同じ構成で動いています。

クラウドのアカウント、オブジェクトストレージ、LLM のキーは要りません。閲覧する人のアカウントも要りません。

## 必要なもの

- Docker（Compose プラグイン付き）と `git`。Linux、macOS、Windows（WSL）のどれでも動きます。
- フィードと時刻表の URL へ、外向きに HTTPS で接続できること。外からこのマシンへの接続は要りません。
- 事業者ごとに、公開されている URL が 2 つ。**GTFS-RT TripUpdates** のフィードと、**GTFS（GTFS-JP）の静的 zip** です。

既知のフィードは [`feeds/`](../feeds/README.md) にあります。判定が `accept` の行は、記録された日付にプローブを通っています。行の `realtime_url` を手順 3 の `--feed-url` に、`static_url` を `--static-url` に使います。

## 1. クローンと設定

```bash
git clone https://github.com/TripAndCode/transit-app.git && cd transit-app
cp .env.example .env
```

`.env` はコピーしたままで動きます。次の変数は、必要なときだけ設定します。

| 変数 | 設定するとき |
| --- | --- |
| `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`、`SESSION_SIGNING_KEY` | ローカル管理者でログインするとき（手順 4）。3 つとも設定します。管理者の 2 行はコメントを外します。キーは `openssl rand -hex 32` で作ります。 |
| `GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET`、`GITHUB_CLIENT_ID`、`GITHUB_CLIENT_SECRET`、`ADMIN_EMAILS`、`SESSION_SIGNING_KEY` | ローカル管理者の代わりに Google と GitHub でログインするとき。クライアントの 4 変数とキーがすべて要ります。`ADMIN_EMAILS` には管理者のメールアドレスを並べます。並べないと、OAuth のログインはすべて拒否されます。詳しくは `.env.example` にあります。 |
| `POLL_INTERVAL_SEC` | ポーリングの間隔を秒で変えるとき。既定は 60 です。`.env.example` ではコメントアウトしてあるので、その行の `#` を外します。 |
| `STANDALONE_PORT`、`PUBLIC_BASE_URL` | ホスト側のポートを 8000 から変えるとき。ポートは `127.0.0.1` だけで待ち受けます。両方をそろえて設定します（`STANDALONE_PORT=9000`、`PUBLIC_BASE_URL=http://localhost:9000`）。ログインは `PUBLIC_BASE_URL` のオリジンからのリクエストだけを受け付けます。 |
| `FORWARDED_HOPS` | アプリの前にリバースプロキシを置くとき。プロキシの段数を書きます。既定は 0 です。「自動化されていないこと」を参照してください。 |
| `POSTGRES_PASSWORD`、`CLICKHOUSE_PASSWORD` | ほかの人がこのマシンの Docker ネットワークに届くとき。既定の `transit` から変えます。データベースは作成時のパスワードを使い続けるので、初回起動の前に設定します。 |

Oracle、R2、天気、LLM の設定は無視して構いません。`GEMINI_API_KEY` と `OPENAI_API_KEY` は空のままにします。そのときは調査ノートのモデルによる回答だけが止まり、ほかはすべて動きます。

## 2. 起動

既存の R2 アーカイブの履歴から始めるときは、この節と次の節は飛ばして 9 節に進みます。

```bash
GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app poller
```

`app poller` を指定すると、スタンドアロン用のサービスだけが起動します。

- 専用の Postgres と ClickHouse。ホストにポートを開かず、専用のボリュームを使います。
- スキーマ更新のステップ（`migrate`）
- アプリ
- ポーラー

`app poller` を付けずに `--profile standalone up` だけを実行しないでください。開発用のデータベース 2 つまで起動します。

初回のビルドには数分かかります。終わったら `PUBLIC_BASE_URL` の URL（既定は <http://localhost:8000>）を開きます。ページは表示されますが、事業者はまだありません。

`GIT_SHA` は、チェックアウト中のコミットをリリースとして記録します。管理画面の運用状況ページに、そのコミット以降に `main` に入った変更へのリンクと一緒に出ます。付けずにビルドすると、コミット不明のリリースになります。

## 3. 事業者を追加する

```bash
docker compose --profile standalone exec app python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

まず `--dry-run` を付けて実行すると、判定だけを表示し、何も書き込みません。URL には `&` がよく含まれるので、引用符は外さないでください。

コマンドは次の順に確かめます。

1. 時刻表をダウンロードします。
2. フィードを 120 秒間ポーリングします。長さは `--probe-seconds` で変えられます。
3. フィードの StopTimeUpdate が、`(trip_id, stop_sequence)` で時刻表と結合できるかを調べます。

出力の最後を読みます。成功すると `verdict: accept`、事業者名、`agency_id` が出て、時刻表の読み込みまで終わっています。`accept` と `accept_empty` 以外の判定では、何も追加されません。

| 判定 | 意味と対処 |
| --- | --- |
| `accept` | StopTimeUpdate の 80% 以上が結合しました。`static_join` で追加されます。 |
| `accept_empty` | `--accept-empty` を付けたときだけ出ます。プローブ中にフィードが何も送りませんでした（運行時間外など）。確認しないまま追加されます。 |
| `name_required` | `agency.txt` に事業者が複数あるか、名前がありません。`--name "..."` を付けて実行し直します。 |
| `feed_taken` | そのフィードの URL は、すでに事業者として登録されています。 |
| `url_rejected` | URL が http(s) でない、プライベートアドレスを指している、またはホスト名を解決できません。 |
| `static_unavailable`、`static_unreadable`、`static_incomplete` | zip をダウンロードできない、読めない、または `trips.txt`・`stops.txt`・`stop_times.txt` に行がありません。 |
| `feed_unreachable`、`not_a_feed`、`empty` | フィードが応答しない、GTFS-RT ではない、またはエンティティがありません。運行時間中に実行し直します。 |
| `no_trip_updates`、`no_trip_ids`、`no_stop_time_updates` | TripUpdate がない、または `trip_id` や停車時刻がありません。 |
| `stop_id_only` | StopTimeUpdate に停留所はあっても `stop_sequence` がなく、結合できません。 |
| `low_join` | 結合したのは 80% 未満です。時刻表とフィードが合っていません。一致しなかった例が出力に出ます。 |

判定のあとに、具体的な理由が出ます。拒否されたときは何も書き込まれず、ポーラーが再試行することもありません。原因を直してから、もう一度実行します。ほかに、次の出力があります。

- `--dry-run` を付けていたとき: 付けずにもう一度実行すると、事業者が追加されます。
- 保存先が読み込みを受け付けられず、何も追加しなかったと出たとき: `docker compose --profile standalone logs migrate` を確認してから、もう一度実行します。
- 事業者は追加したが、時刻表を読み込めなかったと出たとき: `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static --agency-id <id>` を実行します。

列を自分で決めたいとき（別の戦略、`trip_id_pattern`、固定の `agency_id`）は、プローブを使わずに追加します。

1. `agencies.csv` と同じ列の CSV を書きます。
2. `docker compose --profile standalone cp my_agency.csv app:/tmp/my_agency.csv` で、コンテナにコピーします。
3. 上の `add_agency` と同じ形で、`seed_agencies /tmp/my_agency.csv` と `refresh-static` を実行します。

## 4. 管理者としてログインする

閲覧にログインは要りません。管理者は `/login` からログインして管理画面に入ります。事業者管理ページでは、事業者の戦略を編集できます。

ローカル管理者は次の手順で使えるようになります。

1. `.env` に `DEFAULT_ADMIN_USERNAME`、`DEFAULT_ADMIN_PASSWORD`、本物の `SESSION_SIGNING_KEY` を設定します。3 つとも必要です。
2. `docker compose --profile standalone up -d app` を実行します。

キーがないと、アプリは起動しません。理由は `docker compose --profile standalone logs app` に出ます。Google や GitHub でログインする方法は `.env.example` にあります。

## 5. データはいつ出るか

- **ライブ**: ポーラーはサイクルごとに事業者の一覧を読み直すので、追加した事業者を 1 分ほどで拾います。「ライブ」画面には、`add_agency` から数分でその日の便が出ます。
- **概況とレポート**: 日次の集計を読むので、その日が終わってから出ます。最初のポーリングのあと、最初の JST 0 時を過ぎるまでは 0 件のままです。異常ではありません。UTC の日が終わると、その日はアーカイブの内容で置き換わります。
- **運行時間外のフィード**: 最初の便が走るまで、何も出ません。

進み具合は `docker compose --profile standalone logs -f poller` で見られます。

事業者が GTFS-RT の Service Alerts を配信しているときは、管理者が事業者管理ページで、その URL を「運行情報URL」に入力できます。ポーラーが 5 分ごとに読み込み、推移グラフに運行情報として表示します。取得に失敗してもログに残るだけで、便のポーリングには影響しません。

## 6. バックアップ

`scripts/standalone_backup.sh` は、スタックを止めずに 2 つのデータベースをバックアップします。Postgres は `pg_dump` で、ClickHouse は ClickHouse 自身の `BACKUP` で取ります。実行のたびに `BACKUP_DIR` の下に UTC 時刻を名前にしたディレクトリを作り、新しいものから `BACKUP_KEEP` 個を残します。

ホストの crontab（`crontab -e`）で毎晩実行します。

```cron
15 3 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin scripts/standalone_backup.sh >>"$HOME/transit-backup.log" 2>&1
```

cron の `PATH` には Docker が含まれないことがあります。`PATH=` には、`command -v docker` が出すディレクトリを入れてください。

`BACKUP_DIR`、`BACKUP_KEEP`、`BACKUP_PING_URL` は環境変数から読み、なければ `.env` から読みます。`BACKUP_STORE_*` は必ず `.env` に書きます。アップロードは `.env` だけを読むコンテナの中で動くためです。`.env` の値は引用符で囲みません。

| 設定 | 役割 |
| --- | --- |
| `BACKUP_DIR` | 置き場所。絶対パスか `~/` で始まるパスで書きます。既定は `~/transit-backup` です。コミットやイメージのビルドに入り込まないよう、チェックアウトの外に置きます。 |
| `BACKUP_KEEP` | このマシンに残す完全なバックアップの数。既定は 7 です。クラッシュや停電で途中で止まった実行のディレクトリは数に入れず、残すものすべてより古くなったら削除します。 |
| `BACKUP_PING_URL` | 期間 1 日、猶予 2 時間の [healthchecks.io](https://healthchecks.io) 形式のチェック。バックアップが終わると ping し、失敗すると `<URL>/fail` に ping します。失敗した夜も、実行されなかった夜も通知されます。 |
| `BACKUP_STORE_ENDPOINT`、`BACKUP_STORE_BUCKET`、`BACKUP_STORE_ACCESS_KEY_ID`、`BACKUP_STORE_SECRET_ACCESS_KEY` | 各バックアップを、Cloudflare R2 などの S3 互換ストレージの `<BACKUP_STORE_PREFIX>/<時刻>/` にもアップロードします。プレフィックスの既定は `backups` です。キーにはバケットへの書き込み権限が要ります。古いバックアップは、バケットのライフサイクルルールで消すよう設定します。アップロードに失敗してもローカルのコピーは残り、`/fail` に ping します。 |

ClickHouse はバックアップをいったん自分のボリュームに書き、スクリプトがそれを外へコピーします。実行中は、そのディスクにバックアップ 1 つ分の空きが要ります。

各バックアップは 2 つのデータベースの全体を含むので、履歴が増えるほど大きくなります。アーカイブのボリューム（生のポーリング結果）は含みません。取り込み済みの内容は ClickHouse にあるためです。アーカイブも残すとき、またはマシンごと移すときは、スタックを止めて 3 つのボリュームをコピーします。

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

`P` はこのチェックアウトの Compose プロジェクトなので、ループが触るのはその 3 つのボリュームだけです。止めている間ポーラーは何も記録しないので、止めた時間がそのまま欠測になります。アーカイブのボリュームは自動では整理されず、事業者ごと・日ごとに tarball が 1 つずつ増えます。

### 復元

バックアップは空のデータベースにだけ復元できます。新しいマシンか、このチェックアウトの standalone ボリュームを消したあとです。どちらかのデータベースにテーブルがあるとスクリプトは止まるので、既存のデータを上書きすることはありません。

チェックアウトのディレクトリで実行します。

```bash
scripts/standalone_restore.sh ~/transit-backup/20260101T031500Z
docker compose --profile standalone up -d app poller
```

スクリプトは 2 つのデータベースだけを起動して、両方を復元します。続く `up` でスキーマ更新のステップが走り、バックアップより新しいマイグレーションを適用してから、アプリとポーラーを起動します。バックアップの時点から復元までのポーリング結果は欠けます。

バケットから復元するときは、先に `<プレフィックス>/<時刻>/` のフォルダを 1 つ、ストレージのツールでローカルのディレクトリにダウンロードします。

復元が途中で失敗すると、Postgres にはすでにデータが入っていることがあります。その場合、スクリプトは再実行を拒みます。アーカイブは残したまま 2 つのデータベースのボリュームを消し、もう一度実行します。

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

アプリとポーラーが再起動する前に、スキーマ更新のステップ（`gtfs_pipeline.py schema-up`）が走ります。マイグレーションは自動で適用されます。

古い履歴をすでに削除したデータベースでは、保存済みのデータを消すマイグレーションを、このステップが拒否します。そのとき `up` は失敗を報告し、`app` はこのステップを待つので起動しません。

1. 理由を `docker compose --profile standalone logs migrate` で読みます。
2. バックアップを取ります。
3. そのマイグレーションのバージョンを `.env` の `MIGRATE_ALLOW_DESTRUCTIVE_UP` に書き（複数あればカンマ区切り）、`up` をもう一度実行します。

アップグレードは 2 週間に 1 回ほど行い、1 回の変更を小さく保ちます。必要な修正があれば、それより早く行います。毎回、先にスキーマが変わるかどうかを確認します。

```bash
git fetch
git diff --stat HEAD origin/main -- db/
```

ファイルが出たら、`scripts/standalone_backup.sh`（6 節）でバックアップを取ります。そのバックアップでアップグレードをリハーサルしてから、このチェックアウトをアップグレードします。

別のディレクトリに置いた 2 つ目のチェックアウトは、独立した Compose プロジェクトになり、専用のボリュームを持ちます。両方のデータベースをもう 1 組置けるだけのディスクが要ります。

```bash
git clone https://github.com/TripAndCode/transit-app.git ~/transit-rehearsal && cd ~/transit-rehearsal
cp /path/to/transit-app/.env .env
```

コピーした `.env` で `STANDALONE_PORT=9000` と `PUBLIC_BASE_URL=http://localhost:9000` を設定します。`COMPOSE_PROJECT_NAME` の行があれば消します。残すと、コピーがこのチェックアウトと同じプロジェクトになってしまいます。

最新のバックアップを復元し、アプリだけを起動します。ポーラーは起動しません。

```bash
scripts/standalone_restore.sh ~/transit-backup/<最新>
docker compose --profile standalone up -d --build app
docker compose --profile standalone logs migrate
```

スキーマ更新のステップが成功し、<http://localhost:9000> に履歴が出たら、このチェックアウトをアップグレードします。

最後に、`~/transit-rehearsal` の中でだけ `docker compose --profile standalone down -v` を実行してボリュームを消し、ディレクトリも消します。このチェックアウトで同じコマンドを実行すると、本物のデータが消えます。

## 8. 日次のステップを監視する

ポーラーは、日次のステップの結果を [healthchecks.io](https://healthchecks.io) のチェックに報告できます。同じ形式の ping を受け付けるほかのサービスでも構いません。日次のステップは終わった日を履歴とレポートに移すので、これが止まるとレポートが進みません。

1. 期間（Period）1 日、猶予（Grace）2 時間のチェックを作ります。
2. その ping URL を `.env` に `POLLER_PING_URL=<URL>` と書き、ポーラーを再起動します: `docker compose --profile standalone up -d poller`。
3. 最初の ping を確かめます。ポーラーは最初のポーリングの直後にステップを 1 回実行し、どのステージも失敗しなければ ping します。最初のポーリングで何も保存しなかったとき（事業者がまだない、またはすべてのフィードが失敗した）はステップを実行せず、次の UTC 0 時のあとに最初のステップが走ります。

ping が届かないときは、ポーラーのログに理由が出ます。失敗したステージか、送れなかった ping です。URL はログに出ません。

チェックへの報告は次のとおりです。

- **成功**: どのステージも失敗せずにステップが終わるたびに ping します。ふつうは JST 0 時のあとと、UTC 0 時（JST 9 時）のあとの 1 日 2 回です。
- **再試行の使い切り**: あるステージが約 2 時間分の再試行をすべて失敗すると、`<URL>/fail` に ping します。チェックはすぐに通知します。analyze のあとも事業者の集計が最新の締まった日に追いついていないときも、analyze の失敗として扱います。
- **時刻表がない**: 時刻表が読み込まれていない事業者は、取り込みを飛ばします。再試行では直らないので、すぐに `<URL>/fail` に ping します。`refresh-static`（3 節）で時刻表を読み込みます。
- **停止**: ポーラーが止まる、またはステップが終わらないと、ping が途切れます。チェックは最後の ping から 26 時間後に通知します。

失敗のあと、別の日のステップがどのステージも失敗せずに終わると、チェックは正常に戻ります。

## 9. R2 アーカイブから始める

この節は、収集器がすでにフィードを R2 バケットに保存している運用者向けです。たとえば [deploy-railway.ja.md](deploy-railway.ja.md) の Oracle の収集器です。それ以外の方は読み飛ばしてください。

新しいデータベースを空から始めず、バケットにある直近の日々で埋めます。2 節と 3 節の代わりに、ポーラーを初めて起動する前に 1 回だけ行います。ポーラーを起動したあとに行うと、ポーラー自身も同じ日を保存しているため、日次のステップがその日を二重に取り込みます。

1. バケットの設定を `.env` に書きます: `OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ACCESS_KEY_ID`、`OBJECT_STORE_SECRET_ACCESS_KEY`。読み取り専用のキーで足ります。
2. アプリだけを起動します: `GIT_SHA=$(git rev-parse HEAD) docker compose --profile standalone up -d --build app`。
3. `seed_agencies`（3 節）で事業者を追加します。各事業者には、バケットが保存に使っている `agency_id`（`rt/<agency_id>/`）を付けます。このプロジェクト自身のバケットなら `agencies.csv` の行がそれで、`seed_agencies` を引数なしで実行すると、イメージに入っている `agencies.csv` を読み込みます。`add_agency` と `refresh-static` は実行しないでください。追い上げは最初の日に有効だった時刻表を自分で読み込みます。取り込みに時刻表を結合する事業者では、それより新しい時刻表がすでに読み込まれていると拒否します。
4. 計画を読みます。何も書き込みません。

   ```bash
   docker compose --profile standalone run --rm app python scripts/catch_up_from_r2.py --seed-days 7
   ```

   `--seed-days` は、何日前（JST）から始めるかです。`--agency-id <id>` を付けると、その事業者だけに絞ります。繰り返して指定できます。計画は、バケットにアーカイブがない最初の日で、その事業者を止めます。`--allow-gaps` を付けると、そうした日を飛ばして進みます。
5. 同じコマンドに `--apply --analyze` を付けて実行します。データベース名（`transit`）の入力を求められます。コンテナの中にダウンロードし、各日をその日に有効だった時刻表と結合して取り込み、最後に集計を作ります。ダウンロードしたファイルは、`--rm` によってコンテナごと消えます。取り込みに時刻表を使わない事業者は、時刻表を手で読み込むよう計画に出ます。その事業者には、ここで `refresh-static --agency-id <id>`（3 節）を実行します。
6. `.env` から 4 つの設定を消します。このプロファイルでほかに読むものはなく、設定が残っているとポーラーがログに警告を出します。そのうえでポーラーを起動します: `docker compose --profile standalone up -d app poller`。

最初の日には、JST 9 時以降の分だけが入ります。ポーラーを起動した日は、最初のポーリングより前の時間が欠けます。

## 10. サイトを外から監視する

`/health/ready` は、アプリが両方のデータベースに問い合わせできるときに 200 を返します。できないときは 503 を返し、失敗した方を示します。

```json
{"status": "unavailable", "postgres": "ok", "clickhouse": "down"}
```

各データベースの応答は 5 秒まで待つので、どちらかが固まっていても、このエンドポイントは応答します。`/health` はアプリのプロセスが応答することしか示しません。`/api/config` は Postgres が止まっていても応答し続けます。どちらも、サイトが動いていることの確認には使えません。

1. このマシンの外で動く HTTP の死活監視を用意します。ホスティングされたサービスでも、別のホストからのチェックでも構いません。リバースプロキシ経由で `https://<ホスト名>/health/ready` に向けます。
2. 1 分ごとにチェックし、5 分間失敗が続いたら通知するよう設定します。

監視が外で動くので、このマシン、そのネットワーク、リバースプロキシが止まったときにも通知が届きます。これらの停止は、マシンの中からは報告できません。

アプリは起動時にだけ ClickHouse に接続します。そのとき ClickHouse に届かなかった場合、ClickHouse が戻っても、アプリを再起動するまで `/health/ready` と ClickHouse を読むページは失敗し続けます。再起動は `docker compose --profile standalone restart app` です。

## 11. ダイジェストと月次レポートを配信する

サイトは 2 種類の配信を、設定した Slack チャンネルとメールアドレスに自動で送れます。受け取る人にアカウントは要りません。読者が自分で購読する仕組みはなく、誰が何を受け取るかはこのデプロイの設定で決まります。

- **日次ダイジェスト**: 前日（日本時間）の内容を、Slack の Incoming Webhook、メール、またはその両方に送ります。事業者ごとの遅延、その系統自身の過去より悪化した系統、各フィードの状態が入ります。各数値には、元になった停留所イベントの数を付けます。本文の最後に、対象日、遅延の定義、算出方法のバージョンを書きます。
- **月次の協議会向けレポート**: 前の暦月について、事業者ごとの協議会向けサマリーをメールで送ります。添付は、レポートの書き出しメニューで作るのと同じ Excel ファイルです。

系統名や事業者名など、フィード由来の文字列で Slack のワークスペース全体に通知が飛ぶことはありません。

協議会向けレポートは、先にスナップショットとして固定します（[snapshots.ja.md](features/snapshots.ja.md)）。メールにはスナップショット ID と算出方法のバージョンを書き、Excel ファイルにも定義シートと一緒に入れます。あとで再集計しても、数値はスナップショットのリンク先と同じままです。スナップショットは、作成者なしで `月次配信 <YYYY-MM>`（英語では `Monthly delivery <YYYY-MM>`）という題で保存され、`PUBLIC_BASE_URL` が `https://` で始まるときは、メールにそのリンクが入ります。

協議会向けレポートは凍結された機能です。動き続けますが、新しい機能は加えません（[audience.ja.md](features/audience.ja.md#凍結された機能)）。

1. 使うチャンネルの設定を、引用符なしで `.env` に書きます。

   | 設定 | 内容 |
   | --- | --- |
   | `DELIVERY_SLACK_WEBHOOK_URL` | Slack の Incoming Webhook。`https://hooks.slack.com/...` だけを受け付けます。この URL は、そのチャンネルの認証情報です。 |
   | `DELIVERY_SMTP_HOST`、`DELIVERY_SMTP_PORT` | メールサーバー。ポートの既定は 587 で、`ssl` のときは 465 です。 |
   | `DELIVERY_SMTP_SECURITY` | `starttls`（既定）または `ssl`。暗号化せずに送ることはありません。STARTTLS に対応しないサーバーへの送信は失敗します。 |
   | `DELIVERY_SMTP_USERNAME`、`DELIVERY_SMTP_PASSWORD` | メールのアカウント。両方を設定するか、どちらも設定しません。 |
   | `DELIVERY_SMTP_FROM` | 送信元アドレス。To ヘッダーにはこのアドレスだけを書き、宛先はエンベロープで渡します。受信者どうしで互いのアドレスは見えません。 |
   | `DELIVERY_DIGEST_EMAIL_TO`、`DELIVERY_COUNCIL_EMAIL_TO` | ダイジェストと協議会向けレポートの宛先。カンマ区切りで書きます。 |

2. 設定を読み込ませるため、アプリのコンテナを作り直します: `docker compose --profile standalone up -d app`。
3. 配信をオンにします。管理画面の機能フラグページで `scheduled_delivery_enabled` をオンにするか、`.env` に `SCHEDULED_DELIVERY_ENABLED=true` と書いて手順 2 をもう一度行います。オフの間は何も送らず、何も記録せず、そのことをログに出します。`--to` を付けない `digest` は、オフでもダイジェストを表示します。
4. 設定を確かめるため、一度手で送ります。

   ```bash
   docker compose --profile standalone exec app python gtfs_pipeline.py digest --to email
   docker compose --profile standalone exec app python gtfs_pipeline.py deliver-council-report
   ```

   `--to` には `stdout`、`slack`、`email` を指定でき、繰り返せます。`--final` はその日の最後の実行を示します（後述）。`deliver-council-report` は `--month YYYY-MM`、`--locale en`、`--agency-id <id>`（繰り返し可）を受け付けます。既定では、全事業者に日本語で送ります。
5. [`deploy/standalone/delivery.crontab`](../deploy/standalone/delivery.crontab) の各行を、このチェックアウトのパスに直してホストの crontab（`crontab -e`）に加えます。`--to` には、設定したチャンネルだけを残します。ダイジェストは 10:00 と、`--final` 付きで 13:00 と 14:00 に動きます。レポートの行は毎月 2 日から、10:15 と 13:15 に動きます。そのため、ふつうは最初の実行で前の月が締まっています。ホストの時計が日本時間でも UTC でも、どの実行もポーラーの 9:00（日本時間）のステップより後、日本時間の 0 時より前に入ります。そのため、同じ日の実行はすべて同じ日を対象にします。

**二度送らない仕組み**: コマンドを何度実行しても、各チャンネルに送るのは、ダイジェストなら 1 日 1 回、レポートなら 1 か月・1 事業者につき 1 回です。どちらも言語ごとに数えます。`delivery_log` テーブルが、各チャンネルが受け付けたものを記録します。実行は記録にないものだけを送るので、その日 2 回目の実行は、1 回目が送れなかったものだけを送ります。

**期間の確定**: 送ったものは送り直さないので、期間が確定するまでは送りません。ある事業者のある日は、その日の観測をアーカイブから読んだ時点で確定します。ポーラーは各日を、まず JST 0 時にリアルタイム取得の結果から集計し、9:00 のステップでアーカイブの内容に置き換えます。配信は、各日の取得元ごとの件数（`agg_feed_health`）でこれを判断します。

ダイジェストは次のように送ります。

- 対象日が日本時間で終わるまでは送りません。前日の運行日が終わっていない JST 4 時より前の実行は、`--final` を付けても拒否します。
- 10:00 の最初の実行は、その日を記録したすべての事業者がアーカイブから読まれた時点で送ります。その日を記録していない事業者（止まったフィードや運行のない日）は「データなし」と示し、待ちません。ただし、集計が取り込み済みのデータに遅れている事業者がいると待ちます。
- 確定する前の実行は、指定があればダイジェストを表示するだけで、送らず、記録もしません。理由をログに出し、75（`EX_TEMPFAIL`）で終了します。どの事業者もまだその日を記録していないときも、`--final` の実行まで待ちます。
- `--final` を付けた 13:00 と 14:00 の実行は、その時点の内容で送ります。まだリアルタイム取得の値しかない事業者は暫定値、数値のない事業者は「データなし」、集計が遅れている事業者は確定前と、それぞれの欄に示します。止まったフィードがあってもダイジェストは止まらず、ダイジェストの中で知らされます。14:00 の実行は、13:00 が送れなかったものだけを送ります。
- 送れなかった日は、`digest --day YYYY-MM-DD --final --to slack --to email` で手で送ります。

協議会向けレポートは次のように送ります。

- 対象は終わった月だけです。`--month` に今月を指定すると拒否します。
- 各事業者のレポートは、その月の最終日がアーカイブから読まれた時点で固定して送ります。最終日を記録していない事業者は、翌日がアーカイブから読まれたことを条件にします。それまではその事業者を飛ばしてログに出し、実行は 75 で終了します。
- 翌月 7 日からは、その時点の内容で送ります。アーカイブに届かないデプロイでも、レポートは届きます。そのときは、リアルタイム取得だけの日をメール本文に暫定値として並べます。
- その月に観測のない事業者には送りません。失敗とは扱いません。
- cron の実行は前の月を対象にします。次の月に入っても送れていない月は、`deliver-council-report --month YYYY-MM` で手で送るしかありません。その月に固定済みのスナップショットがあれば、それを使います。

**失敗したとき**: 失敗したチャンネルは、理由とともにログに出ます。理由はサーバーのステータスコードかエラーの種類で、URL、アドレス、パスワードは出しません。ほかのチャンネルには送り、コマンドは 1 で終了し、次の実行で失敗したチャンネルにもう一度送ります。終了コードの 1 は送信かレポート作成の失敗だけを、75 は期間の確定を待っていることだけを示します。

メールサーバーが一部の宛先だけを拒否したときは、ほかの宛先には届いています。拒否された数をログに出し、再送はしません。

二重に送るのは、チャンネルが受け付けたあと、記録する前に実行が止まったときだけです。ある期間を意図して送り直すときは、その行を消します。

```bash
docker compose --profile standalone exec standalone-db psql -U transit transit \
  -c "DELETE FROM delivery_log WHERE kind = 'digest' AND period = '2026-12-04'"
```

## 自動化されていないこと

- 事業者が出し直した時刻表の読み込み: `docker compose --profile standalone exec app python gtfs_pipeline.py refresh-static` をもう一度実行します。
- フル構成の定期ジョブが行う、天気と予測の処理。
- アーカイブの tarball をマシンの外へコピーすること、アーカイブの整理。
- ClickHouse の `updates`（取り込んだ観測）から古い月を消すこと。既定ではすべての日を残します。有効にするには `updates_prune_enabled` のスイッチと crontab の行が要ります。手順は [ops-monitoring-deploy.ja.md](ops-monitoring-deploy.ja.md) にあります。
- TLS と公開ホスト名: アプリは `127.0.0.1` だけで待ち受けます。自前のリバースプロキシを前に置き、`.env` の `PUBLIC_BASE_URL` をその公開アドレスに、`FORWARDED_HOPS` をプロキシの段数に設定します。

## トラブルシューティング

- `app` と `poller` が動いているか、再起動を繰り返していないかは、`docker compose --profile standalone ps -a` で確かめられます。
- `app` や `poller` が再起動を繰り返す、または起動しないときは、`docker compose --profile standalone logs app`（または `poller`）を読みます。`SESSION_SIGNING_KEY` がない、または既定値のままのときは、ここに出ます。
- 取り込みが遅れたときは、各回が読む tarball がポーラーのログに出ます。事業者のアーカイブ全体を手で取り込むには、`docker compose --profile standalone exec poller python gtfs_pipeline.py ingest /app/archive/<id>/rt --agency-id <id>` を実行します。
