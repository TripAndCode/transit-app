# Railway にデプロイする

[English](deploy-railway.md) | 日本語

Railway では、このリポジトリのイメージからアプリと 2 つのデータベースを、TLS とドメイン付きで
動かせます。公開 URL が必要で、自分のホストがない場合に使います。マシンがあるなら、代わりに
そこで `standalone` プロファイルを動かします（[deploy-standalone.md](deploy-standalone.md)）。
そちらではポーラーが日次の作業を自分で行います。Railway では、それを自分で予定に組みます。

この文書では、アプリと 2 つのデータベースを用意し、データを読み込み、日次の作業を予定します。

## 始める前に

- Railway のアカウントと、GitHub 上の自分のリポジトリが要ります。
- リポジトリのルートにある `railway.json` が、アプリのサービスを設定します：
  - Dockerfile のビルダーと、`/health` のヘルスチェック
  - デプロイ前コマンドの `python gtfs_pipeline.py schema-up`。このコマンドは `migrate up` を
    実行し、ClickHouse のスキーマを適用し、Railway が `RAILWAY_GIT_COMMIT_SHA` に入れる
    コミットとともにリリースを記録します。記録は管理画面の運用ページに表示されます。何度
    実行しても結果は変わりません。
- すべてのサービスを、**Settings → Source → Branch** で `main` ではなく `production` ブランチに
  向けます。エージェントのセッションは、レビュー済みの PR を、人の別の承認なしに `main` へ
  スカッシュマージすることがあります（AGENTS.md、"Git and pull requests"）。`main` を見ている
  サービスは、そのマージのたびに、誰も試さないうちにデプロイしてマイグレーションを流します。
  `production` が動くのは、人がマージ済みのコミットをそこへ昇格するときだけです
  （[手順 7](#7-更新)）。この昇格がデプロイ前の最後の人によるチェックで、そのプッシュがデプロイの
  引き金になります。
- Postgres はマネージドのアドオンではなく、`db/Dockerfile` から動かします。マイグレーションは
  `postgis`、`vector`、`pg_trgm` の拡張を作りますが、3 つすべてを使えるマネージドの Postgres
  ばかりではないからです。
- データベースには Railway のプライベートネットワークからしか届きません。下の `add_agency` の
  ような一度きりのコマンドは、`app` コンテナの中のシェルで実行します。たとえば Railway CLI の
  `railway ssh --service app` を使います。`railway run` はコマンドを手元のマシンで動かすので、
  プライベートなホストには届きません。
- Railway は、Dockerfile からビルドしたサービスの起動コマンドをシェルを通さずに実行します。
  下の起動コマンドのうち、変数、パイプ、ループを使うものにはシェルが要ります。スクリプトとして
  リポジトリにコミットして `bash <script>` で起動するか、`/bin/sh -c '...'` で包みます。

## 1. Postgres

1. 空のプロジェクトを作ります。
2. **+ New → GitHub Repo →** 自分のリポジトリ。サービス名は `db` にします。
3. `db` → **Settings → Build**：Root Directory は `db`、Builder は **Dockerfile**、
   Dockerfile Path は `Dockerfile`。Dockerfile は拡張の確認スクリプトを自分と同じディレクトリから
   コピーするので、ビルドのコンテキストは `db/` でなければなりません。
4. `db` → **Variables**：

   ```
   POSTGRES_USER=transit
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   POSTGRES_DB=transit
   PGDATA=/var/lib/postgresql/data/pgdata
   ```

5. `db` → **Settings → Volumes → + Volume**。マウント先：

   ```
   /var/lib/postgresql/data
   ```

6. `db` をデプロイし、動き出すまで待ちます。

ボリュームがないと、再デプロイのたびにデータベースが消えます。`PGDATA` はマウント先そのもの
ではなく、その中のディレクトリにします。新しいボリュームには最初から `lost+found` があり、
`initdb` は空でないディレクトリを拒むからです。

公開の TCP プロキシは付けません。ほかのサービスからは `${{db.RAILWAY_PRIVATE_DOMAIN}}` で
参照します。Railway が内部のホスト名を変えても、この参照は正しいままです。

## 2. ClickHouse

GTFS-RT の生の観測（`updates`）は ClickHouse に入ります。独自のイメージは要りません。

1. **+ New → Empty Service**。名前は `clickhouse` にします。
2. `clickhouse` → **Settings → Source → Source Image**：`compose.yml` が固定している
   `clickhouse/clickhouse-server` のイメージとタグ。
3. `clickhouse` → **Variables**。最初の起動で 1 回だけ読まれます：

   ```
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<openssl rand -hex 24>
   CLICKHOUSE_DB=transit
   ```

4. `clickhouse` → **Settings → Volumes → + Volume**。マウント先：

   ```
   /var/lib/clickhouse
   ```

5. `clickhouse` をデプロイし、動き出すまで待ちます。

`db` と同じく、プライベートネットワークの中で `${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}` として
参照します。テーブルは、アプリのデプロイ前コマンドが作ります。

## 3. アプリ

1. **+ New → GitHub Repo →** 同じリポジトリ。サービス名は `app` にします。Railway が
   `railway.json` を読むので、ビルドの設定は要りません。
2. `app` → **Variables**：

   ```
   DATABASE_URL=postgresql://transit:<POSTGRES_PASSWORD>@${{db.RAILWAY_PRIVATE_DOMAIN}}:5432/transit
   CLICKHOUSE_HOST=${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}
   CLICKHOUSE_PORT=8123
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<CLICKHOUSE_PASSWORD>
   CLICKHOUSE_DATABASE=transit
   CLICKHOUSE_SECURE=false
   CRON_SECRET=<openssl rand -hex 32>
   SESSION_SIGNING_KEY=<openssl rand -hex 32>
   DEFAULT_ADMIN_USERNAME=<admin-name>
   DEFAULT_ADMIN_PASSWORD=<long-random-password>
   CORS_ORIGINS=
   ```

3. `app` → **Settings → Networking → Generate Domain**。Railway が TLS 付きの
   `https://<name>.up.railway.app` のアドレスを発行します。
4. `main` を `production` に昇格してデプロイします（[手順 7](#7-更新)）。デプロイログに
   `Applied N migration(s).`、続いて uvicorn の起動が出ます。

変数について：

- `PORT` は Railway が自分で設定します。設定しないでおきます。
- `CRON_SECRET` は毎日のポーク（[手順 5](#5-毎日のポークを設定する)）を守ります。
- 管理画面にはログインが要ります。`DEFAULT_ADMIN_USERNAME` と `DEFAULT_ADMIN_PASSWORD` で、
  ローカルの管理者アカウントが 1 つできます。Google や GitHub でログインできるようになっても、
  この 2 つは残してください。それらが止まったときの入り口になります。どのログインにも本物の
  `SESSION_SIGNING_KEY` が要り、ないとアプリは起動しません。
- Google や GitHub でのログインは任意です。4 つのクライアント変数すべてと `ADMIN_EMAILS`、
  `PUBLIC_BASE_URL` が要ります。一部だけだと、アプリは起動時に止まります
  （[運用 ▸ 設定](operations.ja.md#設定)）。各プロバイダーには、リダイレクト URI として
  `https://<domain>/api/auth/{google,github}/callback` を登録します。
- 画面と API は同じオリジンなので、`CORS_ORIGINS` は空のままにします。
- Ask の自由文の質問には、`GEMINI_API_KEY` などの LLM のキーが要ります。キーがなくても
  アプリは動き、自由文の質問だけが使えなくなります。
- イメージは、アプリの前にあるプロキシが Railway のエッジ 1 つだけだと想定しています
  （`FORWARDED_HOPS=1`）。さらにプロキシを置くなら、`FORWARDED_HOPS` をプロキシの数にします。

デプロイを確かめます：

```bash
curl -fsS https://<your-app>.up.railway.app/health
```

独自ドメインを使うなら、`app` → **Settings → Networking → Custom Domain** で追加し、Railway が
示す CNAME レコードを作り、TLS が出るのを待ちます。SSO を使っているなら、`PUBLIC_BASE_URL`
と、各プロバイダーのリダイレクト URI を更新します。

## 4. データを読み込む

`migrate up` が作るのはスキーマだけです。事業者を追加するまで、事業者は 1 つもありません。
`app` コンテナの中のシェルで実行します：

```bash
python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

まず `--dry-run` を付けると、何も書かずに判定だけを確かめられます。このコマンドは時刻表を
ダウンロードし、フィードを試しに取得して、両者がつながるかを確かめます。判定の一覧と、それぞれに
どう対処するかは
[deploy-standalone.md の 3 節](deploy-standalone.md#3-事業者を追加する)にあります。

その後のデータは、毎日のポーク（次の手順）から入ります。すぐに最初のサンプルを取るには：

```bash
python gtfs_pipeline.py ingest_live
```

`ingest_live` は、呼ぶたびに各事業者のフィードを 1 回ずつ `updates_live` に取り込みます。
サンプルが履歴とレポートに入るのは、JST の 0 時を過ぎたポークがその日を昇格したときです。

事業者のリアルタイム行を時刻表につなぐには、先に時刻表を読み込んでおく必要があります。
`ingest` と `ingest_live` は、時刻表のない事業者を拒否します（終了コード 78）。時刻表が
ひとりでに読み込み直されることはありません。事業者が新しいダイヤを公開したら、管理画面の
Agencies ページから読み込み直すか、`python gtfs_pipeline.py refresh-static --agency-id <id>` を
実行します。手元の zip を読み込むときは `load_static <zip-or-dir> --agency-id <id>` を使います。

## 5. 毎日のポークを設定する

`POST /internal/cron/ingest` は `updates_live` を履歴に移します。事業者ごとにフィードを取得し、
締まった JST の日をすべて `updates` に昇格し、analyze を実行します。管理画面の取り込みも、
必要なときに同じことをします。ClickHouse は取得から 3 日たった日を `updates_live` から消すので、
その間に昇格しなかった日は失われます。アプリの中に、この呼び出しを予定するものはありません。
デプロイに頼る前に、スケジューラーが本当に呼んでいるかを確かめます。

少なくとも 1 日 2 回ポークします：

- JST の 0 時を過ぎてすぐに 1 回。各日がすぐに履歴に入ります。
- 事業者の現地時刻で 07:00〜20:00 のあいだに 1 回。事業者ごとに RT フィールドのカバレッジ
  判定を更新するのは、この時間帯のポークだけです。判定が切れると、その事業者ではいくつかの
  レポートが空になります
  （[RT フィールドのカバレッジの判定](features/admin-control-room.ja.md#rt-フィールドのカバレッジの判定)）。

Railway の cron サービス 1 つで両方をまかなえます。同じリポジトリからサービスを作り、
**Cron Schedule** を `5 1,15 * * *` にします（JST の 00:05 と 10:05。Railway は予定を UTC で
読みます）。`APP_URL`（アプリの `https://` アドレス）と同じ `CRON_SECRET` を設定し、次の
起動コマンドを使います。イメージには `curl` がないので、Python で送ります：

```bash
python -c "import os, urllib.request as u; u.urlopen(u.Request(os.environ['APP_URL'] + '/internal/cron/ingest', method='POST', headers={'X-Cron-Secret': os.environ['CRON_SECRET']}), timeout=60)"
```

エンドポイントはすぐに 202 を返し、作業は裏で進めます。ヘッダー付きの POST を送れる
スケジューラーなら、ほかのものでもかまいません：

```bash
curl -fsS -X POST "https://<your-app>.up.railway.app/internal/cron/ingest" -H "X-Cron-Secret: $CRON_SECRET"
```

コレクターがなければ、リアルタイムのデータはこのポークからしか入りません。ポーク 1 回で事業者
ごとにサンプルが 1 つ取れ、1 日の履歴はそのサンプルがすべてです。日を密にしたいなら、ポークを
増やすか、コレクターから送ります（次の手順）。

## 6. コレクターがフィードを R2 にアーカイブするなら

コレクターは、自分の間隔ですべてのフィードをポーリングし、日ごとに S3 互換のバケットに
保存します。`oracle_cloud/v3/` にある Oracle コレクターの手順は
`docs/ops-monitoring-deploy.ja.md` にあります。コレクターを使うと、次の 2 つが加わります。

**ストリーミング。** ポーリングのたびに、結果をアプリへ直接送れます。`app` とコレクターの
両方に `COLLECTOR_INGEST_SECRET` を設定し、コレクターの送り先を
`https://<your-app>/internal/collector` にします
（[アプリへの送信](ops-monitoring-deploy.ja.md#アプリへの送信)）。ポークは、コレクターが
送ったものからその日を昇格します。

**アーカイブの取り込み。** スケジュールされたサービスが、昇格した日を、すべてのポーリングを
含む完全なアーカイブで置き換えます。同じリポジトリからサービスを作り、**Cron Schedule** は
コレクターが毎日アップロードする時刻より後にします。変数は次のとおりです：`app` と同じ
`DATABASE_URL` と `CLICKHOUSE_*`、`OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、
`OBJECT_STORE_ACCESS_KEY_ID` と `OBJECT_STORE_SECRET_ACCESS_KEY` に読み取り専用のキーの組、
空白で区切った事業者 ID の `AGENCY_IDS`。アプリのイメージには `aws` CLI がないので、この
サービスがビルドするイメージに加えるか、`aws s3 sync` の行をほかのバケットのクライアントに
置き換えます。起動コマンドのスケッチです。手直しして使います：

```bash
export AWS_ACCESS_KEY_ID="$OBJECT_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$OBJECT_STORE_SECRET_ACCESS_KEY"
for id in $AGENCY_IDS; do
  aws s3 sync "s3://$OBJECT_STORE_BUCKET/rt/$id/" "/tmp/zips/$id" \
    --endpoint-url "$OBJECT_STORE_ENDPOINT" --exclude '*' \
    --include "$(date -u -d '2 days ago' +%Y%m%d).tar.gz" \
    --include "$(date -u -d yesterday +%Y%m%d).tar.gz"
done
failed=0
for id in $AGENCY_IDS; do
  for attempt in 1 2 3; do
    python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id"
    code=$?
    [ "$code" -eq 75 ] && [ "$attempt" -lt 3 ] || break
    sleep 60
  done
  [ "$code" -eq 0 ] || failed=1
done
python gtfs_pipeline.py analyze_all || failed=1
exit "$failed"
```

この形にしている理由：

- 各アーカイブ `rt/<id>/<YYYYMMDD>.tar.gz` は UTC の 1 日分なので、翌日の 09:00 JST まで
  続きます。`ingest` が書くのは締まった JST の日だけで、昇格した日を置き換えるのは、フォルダに
  その日にかかる UTC の 2 つのアーカイブがそろっているときだけです。そのため 2 日分を取得します。
- `ingest` は事業者ごとに 1 回、`analyze_all` はループの後に 1 回だけ実行します。終了コード
  75 は、取り込みのロックが使用中だったか、ある日の扱いが決まらなかったことを示します。どちらも
  同じファイルでやり直せば解けます。ファイルはジョブが終わると消えるので、ループは次の事業者に
  進む前にやり直します。やり直しを使い切ると、その日は両方のソースを持ったままになり、
  `analyze_all` はその日を二重に数えます。あとで、その日を含むフォルダーで ingest が走ると
  解消します。
- 終了コード 78 は、その事業者に時刻表がないことを示します。時刻表を読み込んでから
  （[手順 4](#4-データを読み込む)）、その日を手で取得し直して取り込みます。
- どこかの手順が失敗すると、ジョブは 0 以外で終了します。Railway はその実行を失敗として
  表示します。

`updates` の削除をオンにするなら、`analyze_all` の後に `python gtfs_pipeline.py prune-updates`
を加えます
（[保存の下限と `updates` の削除](ops-monitoring-deploy.ja.md#保存の下限と-updates-の削除)）。

時刻表の変更をまたぐ未処理の期間には、このループではなく `scripts/catch_up_from_r2.py` を
使います。`ingest` はすべての行を実行時に読み込まれている時刻表につなぎますが、このスクリプトは
アーカイブした各時刻表を、それが有効になった日に読み込みます。変数は同じものを読み、計画を
表示し、`--apply` を付けない限り何も変えません。

アーカイブのバケットにはライフサイクルのルールを設定しません。完全な履歴はこのバケットにしか
なく、期間は `oracle_cloud/v3/bin/prune-r2.sh` が
[データの保存期間](ops-monitoring-deploy.ja.md#データの保存期間)のとおりに区切っています。

## 7. 更新

`main` にプッシュしても、何もデプロイされません。デプロイが起きるのは、レビュー済みの `main` の
コミットを `production` に昇格したときだけです：

```bash
# 1. Review what's new since the last promotion.
git fetch origin --tags
git diff "$(git describe --tags --match 'deploy-*' --abbrev=0 origin/main)"..origin/main

# 2. If it looks good, promote — this push is what actually triggers the
#    Railway deploy. Tag only once it succeeds: the tag is the durable
#    "reviewed up to here" marker step 1 diffs from.
PROMOTION=$(git commit-tree 'origin/main^{tree}' -p origin/production -p origin/main \
  -m "Promote main to production")
git push origin "$PROMOTION:production"
TAG="deploy-$(date -u +%Y-%m-%dT%H%M%SZ)"
git tag "$TAG" origin/main
git push origin "$TAG"
```

- 昇格は、それ自体が 1 つのコミットで、`main` のツリーと、`production` と `main` の 2 つの親を
  持ちます。`origin/main` をそのまま `production` にプッシュすると拒否されます。`production` は、
  `main` にない過去の昇格コミットを持っているからです。
- 昇格をスカッシュしないでください。スカッシュすると `production` の親が古い `main` のコミット
  1 つだけになり、次の昇格で、どちらの側も変えていないファイルの競合が報告されます。
- 最初の昇格では `deploy-*` タグがまだありません。`git diff` は飛ばして `git log` で `main` の
  履歴を読み、`git push origin origin/main:production` でブランチを作ります。

そのあと Railway は `app` をビルドし直し、デプロイ前コマンドを実行し、`/health` が通ったところで
切り替えます。`db` がデプロイし直されるのは、`db/Dockerfile` が変わったときだけです。ボリュームは
デプロイをまたいで残ります。

- **大きなテーブルへの新しいインデックス。** `migrate up` はインデックスをトランザクションの
  中で作り、作り終えるまでそのテーブルへの書き込みを止めます。そのようなマイグレーションを
  デプロイする前に、プライベートネットワークの中で `psql "$DATABASE_URL" -f
  scripts/prebuild_indexes_concurrently.sql` を実行します。インデックスを `CONCURRENTLY` で作り、
  適用済みのものは飛ばします。無効なインデックスの確かめ方は、ファイルの先頭にあります。
- **データを失うマイグレーション。** `updates` の削除が保存の下限を設定した後は、`migrate up`
  がそのようなマイグレーションを拒否し、何も変えないままデプロイが失敗します。通すには、その
  デプロイのあいだだけ `app` に `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>` を設定し、終わったら
  外します。

## 8. バックアップ

バックアップもプロジェクトの中で、プライベートなホストを指す `DATABASE_URL` を持つ
スケジュールされたサービスとして動かします。バケットはバックアップ専用に分けます。そのキーには
書き込みを許し、古いダンプは専用のライフサイクルのルールで消します。アーカイブのバケットは
すべてを残します。変数の名前は `.env.example`（`BACKUP_STORE_*`）にあります。

アプリのイメージには `pg_dump` も `aws` CLI もないので、このサービスは両方を含むイメージから
ビルドします。`db/Dockerfile` は Postgres 14 を動かすので、`pg_dump` は 14 以降にします。
起動コマンド：

```bash
set -o pipefail
export AWS_ACCESS_KEY_ID="$BACKUP_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$BACKUP_STORE_SECRET_ACCESS_KEY"
pg_dump "$DATABASE_URL" | gzip | \
  aws s3 cp - "s3://$BACKUP_STORE_BUCKET/backups/transit-$(date -u +%F).sql.gz" \
  --endpoint-url "$BACKUP_STORE_ENDPOINT"
```

`pipefail` があると、`pg_dump` の失敗で空のダンプを上げることなく、ジョブが失敗します。
ClickHouse の `updates` は、R2 のアーカイブがあればそこから作り直せます。

## トラブルシューティング

| 症状 | 確かめること |
|---------|-------|
| 再デプロイの後にデータベースが空 | `db` のボリュームが `/var/lib/postgresql/data` にマウントされていない。 |
| 最初の起動で `db` が `initdb: error` を出して再起動を繰り返す | `PGDATA` がマウント先の中のディレクトリではなく、マウント先そのものになっている。 |
| `/health` が失敗する | デプロイのログ。たいてい `DATABASE_URL` の誤りで、`${{db.RAILWAY_PRIVATE_DOMAIN}}` とポート 5432 を使う必要がある。 |
| `db` に `connection refused` | `db` が最初の起動を終えていないか、URL が公開のアドレスを使っている。 |
| マイグレーションが動かなかった | `railway.json` の `preDeployCommand` がサービスに届いているか（**Settings → Deploy**）。 |
| アプリが起動しない | ログに原因が出る。ログインを設定したのに `SESSION_SIGNING_KEY` がないか、SSO の変数が一部しかない。 |
| `POST /internal/cron/ingest` が 401 か 503 を返す | 401：`X-Cron-Secret` ヘッダーが `app` の `CRON_SECRET` と一致しない。503：`app` に `CRON_SECRET` が設定されていない。 |
| レポートがある日で止まっている | JST の 0 時を過ぎたポークが動いていない。cron サービスの実行履歴を確かめる。 |
| Ask が「No AI provider is configured.」と答える | `CHAT_PROVIDERS` のどのプロバイダーにもキーがない。アプリのほかの部分は動く。 |
| 再デプロイの後、最初の起動が遅い、または `/health` がタイムアウトする | まずデプロイの `PUBLISH_IMAGE` と `CREATE_CONTAINER` の所要時間を見る。大きなイメージは、アプリが始まる前にホストへ取得するのに時間がかかる。 |
| 誰も Google や GitHub でログインできない | 閲覧者には影響しない。`/login` からローカルの管理者アカウントでログインする。 |
