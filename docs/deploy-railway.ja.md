# Railway にデプロイする

[English](deploy-railway.md) | 日本語

Railway では、GitHub にあるこのリポジトリのコピーのイメージから、アプリと 2 つのデータベースを、TLS とドメイン付きで動かせます。自分のホストがなく、公開 URL が必要なときに使います。マシンがあるなら、代わりに `standalone` プロファイルを動かします（[deploy-standalone.md](deploy-standalone.md)）。そちらではポーラーが日次の作業をします。Railway では、それを自分で予定に組みます。

## 始める前に

- `railway.json` がアプリのサービスを設定します。Dockerfile のビルダー、`/health` のヘルスチェック、デプロイ前コマンドの `python gtfs_pipeline.py schema-up` です。このコマンドは `migrate up` を実行し、ClickHouse のスキーマを適用します。
- すべてのサービスを、**Settings → Source → Branch** で `main` ではなく `production` ブランチに向けます。`main` を見ているサービスは、マージのたびに、試さないうちにデプロイとマイグレーションを行います。`production` が動くのは、人がコミットを昇格するときだけです（[手順 7](#7-更新)）。
- Postgres は `db/Dockerfile` から動かします。マイグレーションが `postgis`、`vector`、`pg_trgm` を必要とするためです。
- どちらのデータベースにも公開の TCP プロキシを追加せず、プライベートネットワークからだけ届くようにします。一度きりのコマンドは `railway ssh --service app` で実行します。`railway run` は手元のマシンで動きます。
- Railway は、Dockerfile からビルドしたサービスをシェルなしで起動します。変数やパイプを使う起動コマンドは `/bin/sh -c '...'` で包みます。

## 1. Postgres

1. 空のプロジェクトを作り、**+ New → GitHub Repo →** 自分のリポジトリを `db` という名前で追加します。**Settings → Build** で Root Directory を `db`、Builder を **Dockerfile**、Dockerfile Path を `Dockerfile` にします。
2. **Variables**：`POSTGRES_USER=transit`、`POSTGRES_PASSWORD=<openssl rand -hex 24>`、`POSTGRES_DB=transit`、`PGDATA=/var/lib/postgresql/data/pgdata`。
3. `/var/lib/postgresql/data` にボリュームを付けて、デプロイします。

ボリュームがないと、再デプロイのたびにデータベースが消えます。`PGDATA` はマウントの中のディレクトリにします。`initdb` は、マウントそのものを使うことを拒むためです。

## 2. ClickHouse

1. **+ New → Empty Service** で `clickhouse` を作り、ソースのイメージには `compose.yml` が固定している `clickhouse/clickhouse-server` のイメージとタグを使います。
2. **Variables**（初回の起動で読みます）：`CLICKHOUSE_USER=transit`、`CLICKHOUSE_PASSWORD=<openssl rand -hex 24>`、`CLICKHOUSE_DB=transit`。
3. `/var/lib/clickhouse` にボリュームを付けて、デプロイします。

## 3. アプリ

1. **+ New → GitHub Repo →** 同じリポジトリを `app` という名前で追加します。
2. **Variables**：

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

3. **Settings → Networking → Generate Domain** で、`https://<name>.up.railway.app` のアドレスができます。
4. `main` を `production` に昇格してデプロイします（[手順 7](#7-更新)）。

- ローカル管理者は、SSO を使うときも設定したままにします。ログインには本物の `SESSION_SIGNING_KEY` が要り、ないとアプリは起動しません。Google や GitHub のログインには 4 つのクライアント変数、`ADMIN_EMAILS`、`PUBLIC_BASE_URL` がすべて要り、一部だけだとアプリは起動しません（[運用 ▸ 設定](operations.ja.md#設定)）。プロバイダーごとに `https://<domain>/api/auth/{google,github}/callback` を登録します。
- イメージは、手前にプロキシが 1 つあると想定しています（`FORWARDED_HOPS=1`）。それが Railway のエッジです。プロキシを足したら、その段数に変えます。

自分のドメインを使うときは、**Settings → Networking → Custom Domain** に追加し、Railway が示す CNAME レコードを作ります。SSO を使うなら `PUBLIC_BASE_URL` とリダイレクト URI も更新します。

## 4. データを読み込む

`migrate up` が作るのはスキーマだけです。事業者を追加します。先に `--dry-run` を付けます。

```bash
python gtfs_pipeline.py add_agency \
  --feed-url 'https://example.test/trip_updates.pb' --static-url 'https://example.test/gtfs.zip'
```

判定の意味は [deploy-standalone.md の 3 節](deploy-standalone.md#3-事業者を追加する)にあります。そのあとは、データが毎日のポークで届きます。`python gtfs_pipeline.py ingest_live` で最初のサンプルを取れます。

`ingest` と `ingest_live` は、時刻表のない事業者を拒否します（終了コード 78）。時刻表は、管理画面の事業者ページか `refresh-static --agency-id <id>` で読み込みます。手元の zip は `load_static <zip-or-dir> --agency-id <id>` で読み込めます。

## 5. 毎日のポークを設定する

`POST /internal/cron/ingest` は、各事業者のフィードをポーリングし、終わった JST の日を `updates_live` から `updates` に昇格し、analyze を実行します。`updates_live` は 3 日で日を捨てるので、昇格されなかった日は失われます。アプリ自身はこのエンドポイントを呼びません。スケジューラーが呼ぶことを確かめてください。

1 日に 2 回以上ポークします。JST 0 時のあとすぐと、事業者の現地時間の 07:00 から 20:00 の間に 1 回です。この時間帯だけが、事業者ごとの [RT フィールドのカバレッジ判定](features/admin-control-room.ja.md#rt-フィールドのカバレッジ判定)を更新します。更新がないと、一部のレポートが空になります。

Railway の cron サービス 1 つで両方できます。同じリポジトリから作り、**Cron Schedule** を `5 1,15 * * *`（JST の 00:05 と 10:05。Railway は UTC で読みます）にし、変数 `APP_URL` と `CRON_SECRET` を与え、次を起動コマンドにします（イメージに `curl` はありません）。

```bash
python -c "import os, urllib.request as u; u.urlopen(u.Request(os.environ['APP_URL'] + '/internal/cron/ingest', method='POST', headers={'X-Cron-Secret': os.environ['CRON_SECRET']}), timeout=60)"
```

エンドポイントはすぐに 202 を返し、処理は裏で行います。401 は `X-Cron-Secret` が `CRON_SECRET` と違うこと、503 は未設定のことです。コレクターがなければ、このポークが唯一のリアルタイムのデータです。

## 6. コレクターがフィードを R2 にアーカイブするなら

コレクター（[手順書](ops-monitoring-deploy.ja.md)）は、毎日のポーリング結果を S3 互換のバケットに保存します。使うと、次の 2 つが加わります。

**ストリーミング。** `app` とコレクターに `COLLECTOR_INGEST_SECRET` を設定し、コレクターの送り先を `https://<your-app>/internal/collector` にします。

**アーカイブの取り込み。** コレクターの日次アップロードのあとに動く予定のサービスが、昇格した日を完全なアーカイブで置き換えます。必要なのは、アプリと同じ `DATABASE_URL` と `CLICKHOUSE_*`、読み取り専用のキーを付けた `OBJECT_STORE_*` のバケット変数、そして `aws` CLI などのバケットのクライアントです。アプリのイメージには入っていません。事業者ごとに、次を行います。

1. 直近 2 つの UTC の日の `rt/<id>/<YYYYMMDD>.tar.gz` を 1 つのフォルダーに同期します。`ingest` は、フォルダーに両方の UTC のアーカイブがあるときだけ、昇格した日を置き換えるためです。
2. `python gtfs_pipeline.py ingest <folder> --agency-id <id>` を実行します。終了コード 75 のときは、間を置いて再試行します。

全事業者のあとで、`python gtfs_pipeline.py analyze_all` を 1 回実行します。どれかのステップが失敗したら、ジョブは 0 以外で終了します。

- 終了コード 75 は、取り込みのロックが使用中か、ある日が未確定だということです。再試行を使い切ると、その日は二重に数えられたままになり、あとの取り込みが確定させます。
- 終了コード 78 は時刻表がないことです。読み込んで（[手順 4](#4-データを読み込む)）から、手で取り込み直します。

時刻表の変更をまたぐ未取り込みの分は、代わりに [`scripts/catch_up_from_r2.py`](operations.ja.md#履歴) が必要です。`updates` の削除を有効にしているなら、`analyze_all` のあとに `prune-updates` を足します。アーカイブのバケットに、ライフサイクルルールは設定しません。完全な履歴はそこにしかなく、`prune-r2.sh` がすでに[保存期間](ops-monitoring-deploy.ja.md#データの保存期間)で区切っています。

## 7. 更新

`main` へのプッシュでは何もデプロイされません。レビュー済みの `main` のコミットを `production` に昇格します。

```bash
git fetch origin --tags
git diff "$(git describe --tags --match 'deploy-*' --abbrev=0 origin/main)"..origin/main

PROMOTION=$(git commit-tree 'origin/main^{tree}' -p origin/production -p origin/main \
  -m "Promote main to production")
git push origin "$PROMOTION:production"
TAG="deploy-$(date -u +%Y-%m-%dT%H%M%SZ)"
git tag "$TAG" origin/main
git push origin "$TAG"
```

プッシュがデプロイの引き金です。タグは、成功したあとに付けます。

- 昇格は、親が 2 つのコミットそのものです。`origin/main` を直接プッシュすると拒否され、スカッシュすると次の昇格が壊れます。
- 初回は `production` ブランチも `deploy-*` タグもまだないので、差分を飛ばし、`git push origin origin/main:production` でブランチを作ります。

注意が要るのは、次の 2 つです。

- **大きなテーブルへの新しいインデックス。** デプロイの前に、`psql "$DATABASE_URL" -f scripts/prebuild_indexes_concurrently.sql` をプライベートネットワークから実行します（[理由](../db/migrations/README.ja.md)）。
- **データを失うマイグレーション。** 保存の下限があると、デプロイは安全に失敗します。そのデプロイの間だけ、`app` に `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>` を設定し、終わったら外します。

## 8. バックアップ

`DATABASE_URL` を持つ予定のサービスで、`pg_dump "$DATABASE_URL" | gzip` を `aws s3 cp -` につなぎ（`set -o pipefail` 付き）、別のバックアップ用バケットに送ります。キーは書き込みができるものにし、バケットのライフサイクルルールで古いダンプを消します（変数は `.env.example` の `BACKUP_STORE_*`）。イメージには `aws` と、バージョン 14 以上の `pg_dump` が要ります。ClickHouse の `updates` は、R2 のアーカイブから作り直せます。

## トラブルシューティング

- **`/health` が失敗する、またはアプリが起動しない。** デプロイのログに原因が出ます。多いのは、`DATABASE_URL` が `${{db.RAILWAY_PRIVATE_DOMAIN}}:5432` を向いていないか、`SESSION_SIGNING_KEY` がないことです。`db` への `connection refused` は、`db` の初回起動が終わっていないこともあります。
- **初回起動が遅い、または再デプロイ後に `/health` がタイムアウトする。** まずデプロイの `PUBLISH_IMAGE` と `CREATE_CONTAINER` にかかった時間を見ます。イメージが大きいと、アプリが起動する前の取得に時間がかかります。
- **レポートがある日で止まる。** 日本時間の 0 時を過ぎてもポークが動いていません。cron サービスの実行を確かめます。
