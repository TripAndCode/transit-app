# Railway にデプロイする

[English](deploy-railway.md) | 日本語

> **本番は、1 台のホストで `standalone` の Compose プロファイルを動かします**
> （[deploy-standalone.md](deploy-standalone.md)、
> 英語: [deploy-standalone.en.md](deploy-standalone.en.md)）。そちらには、
> 更新とその頻度、バックアップ、R2 のアーカイブからの立ち上げも載っています。
> Railway は、公開 URL が必要でホストが用意できない場合の代替です。

最も手間の少ない方法です。Railway は**既存の Docker イメージ**をそのまま動かします。アプリ
（`Dockerfile`、SPA を組み込み済み）と、独自の PostGIS+pgvector の DB（`db/Dockerfile`）を、
プライベートネットワーク上で、無料の TLS と管理されたドメイン付きで動かします。堅牢化する
ボックスも、Caddy も、SSH も要りません。

**Railway のすべてのサービスを、`main` ではなく `production` ブランチに向けてください。**
エージェントのセッションは、レビュー済みの PR を、人間の別の承認なしに `main` へスカッシュ
マージすることがあります（AGENTS.md、"Git and pull requests"）。`main` を監視するサービスは、
そのマージのたびにデプロイし、`preDeployCommand` のマイグレーションも実行します。実際のデプロイ
で誰かが試す前にです。`main` は統合用のブランチです。`production` が動くのは、人がマージ済みの
コミットをそこへ昇格するときだけです（手順 6）。この昇格がデプロイ前の最後の人間によるチェック
ポイントで、そのプッシュがデプロイの引き金になります。

費用：使った分だけの従量課金で、サーバー運用は要らず、git push でデプロイできます。Linux の
ボックスを自分で管理したくない場合に選んでください。

> **マネージド Postgres のアドオンを使わない理由** マイグレーション `0001` は
> `CREATE EXTENSION postgis / vector` を実行し、`0012` は `pg_trgm` を加えます。マネージドの PG
> のすべてが 3 つとも対応しているわけではありません。Railway で独自の `db/Dockerfile` を動かせば、
> アプリと DB が 1 つの従量課金にまとまり、「このプラットフォームに必要な拡張があるか」という
> 問題を最初から避けられます。

---

## 0. 前提条件

- [Railway](https://railway.com) のアカウント（Hobby プランで足ります）。
- GitHub にプッシュ済みのリポジトリ。
- `railway.json`（リポジトリのルート）。アプリのサービスを Dockerfile のビルダーに固定し、
  `/health` のヘルスチェックを定め、リリースのたびに**デプロイ前コマンド**として
  `gtfs_pipeline.py schema-up`（`migrate up`、続けて ClickHouse のスキーマ）を実行します。Fly の
  `release_command` に相当する Railway の仕組みです。`migrate up` は冪等（`schema_migrations`
  で管理）なので、再実行しても何も起きません。`updates` の削除が保存の下限を設定したあとは、
  `migrate up` は、その下限より前の集計の行を失う未適用のマイグレーションを拒否し、デプロイは
  何も適用される前に失敗します。通すには、そのリリースの間だけ、サービスに
  `MIGRATE_ALLOW_DESTRUCTIVE_UP=<version>[,<version>]` を設定し、あとで外します
  （`docs/ops-monitoring-deploy.ja.md` の「保存の下限と `updates` の削除」を参照）。このステップは
  続けて、リリースを管理画面の Ops ページ向けに記録します。GitHub からのデプロイで Railway が
  `RAILWAY_GIT_COMMIT_SHA` に設定するコミットを名前として使います。
- 任意の CLI：`npm i -g @railway/cli` のあと `railway login`。以下の手順はダッシュボードで進め
  ます。CLI が要るのは、`railway run` の単発の作業（手元の Mac からのマイグレーション、その場の
  psql）だけです。

---

## 1. プロジェクトと DB サービスを作る

1 つのプロジェクトに 2 つのサービスを置きます。アプリをつなぐときにプライベートなホスト名が
あるように、**先に DB** を作ります。

1. New Project → **Empty Project**。
2. **+ New → GitHub Repo → あなたの `transit-app`**。このサービスに `db` と名前を付けます。
3. `db` サービス → **Settings → Source → Branch**：既定（`main`）から **`production`** に変えます。
   このガイドのすべてのサービス（`db`、`app`、`ingest`）で行います。理由は上の注意を参照して
   ください。
4. `db` サービス → **Settings → Build**：
   - Root Directory: `db`
   - Builder: **Dockerfile**
   - Dockerfile Path: `Dockerfile`

   ルートディレクトリを指定することで、ビルドコンテキストが `db/` になり、ほかのすべての呼び出し
   元と揃います。Dockerfile は拡張機能のゲートを自分の隣からコピーするので、リポジトリのルート
   をコンテキストにすると解決できず、ビルドは COPY で失敗します。
5. `db` → **Variables**（`db/Dockerfile` がベースにする `postgres` イメージが読みます）：
   ```
   POSTGRES_USER=transit
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   POSTGRES_DB=transit
   PGDATA=/var/lib/postgresql/data/pgdata
   ```
   `PGDATA` は、下のボリュームのマウントパスそのものではなく、その下のサブディレクトリにして
   ください。Railway のブロックストレージのボリュームは `lost+found` ディレクトリが入った状態で
   届き、`initdb` は空でないディレクトリを新規として扱うことを拒みます。これがないと、初回の起動の
   たびに `initdb: error:
   directory "/var/lib/postgresql/data" exists but is not empty` でクラッシュを繰り返します。
6. `db` → **Settings → Volumes → + Volume**、マウントパス：
   ```
   /var/lib/postgresql/data
   ```
   **これがないと、再デプロイのたびにデータベースが消えます。** デプロイ全体で状態を持つのは
   ここだけです。
7. `db` をデプロイします。動き出すまで待ちます。

> Postgres には**プライベートネットワークからだけ**届きます。パブリックな TCP プロキシは付け
> ないでください。アプリは compose の `db` サービスと同じように、内部で話します。ほかの
> サービスからは、`db.railway.internal` のような名前を直書きせず、`${{db.RAILWAY_PRIVATE_DOMAIN}}`
> （Railway 独自の変数展開の書式）で参照します。正確なホスト名は Railway の実装の詳細で、参照
> なら、それが変わっても正しいままです。手順 1b の `clickhouse` サービスも同じ決まりです。毎日の
> ingest とバックアップのジョブ（手順 4 と 7）もプロジェクトの**内側**で動くので、外部から DB に
> 届く必要はまったくありません。

---

## 1b. ClickHouse サービスを作る

生の GTFS-RT の `updates` は Postgres ではなく ClickHouse にあります（AGENTS.md ▸ Architecture
pointers を参照）。上の `db` が受け持つのは、OLTP、集計、pgvector の側だけです。`db` と違い、
ClickHouse には独自の拡張が要らないので、このサービスは公式イメージからそのままデプロイします。
Dockerfile も、リポジトリのチェックアウトも要りません。

1. **+ New → Empty Service**。名前を `clickhouse` にします。
2. `clickhouse` → **Settings → Source → Source Image**：`clickhouse/clickhouse-server` のイメージ
   と、`compose.yml` が固定しているタグを設定します。開発と本番で ClickHouse の挙動を同じに
   するためです。
3. `clickhouse` → **Variables**（公式イメージ自身のブートストラップ用の変数で、初回の起動時に
   一度だけ読まれます）：
   ```
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<openssl rand -hex 24>
   CLICKHOUSE_DB=transit
   ```
4. `clickhouse` → **Settings → Volumes → + Volume**、マウントパス：
   ```
   /var/lib/clickhouse
   ```
   `db` のボリュームと同じ理由です。これがないと、再デプロイのたびに `updates` テーブルが空から
   始まります。
5. `clickhouse` をデプロイします。動き出すまで待ちます。

> `db` と同じく、ClickHouse には**プライベートネットワークからだけ**届きます。TCP プロキシも
> 公開ポートもありません。ほかのサービスからは、`.railway.internal` の名前を直書きせず、
> `${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}`（Railway 独自の変数展開の書式）で参照します。正確な
> ホスト名は Railway の実装の詳細で、参照なら、それが変わっても正しいままです。`app` の
> デプロイ前コマンド（手順 2.3）は、`migrate up` が Postgres に適用するのと同じように
> ClickHouse のスキーマを適用するので、このサービスが存在して届くこと以外に、ここで手作業の
> ブートストラップはありません。

---

## 2. app サービスを作る

1. **+ New → GitHub Repo → 同じ `transit-app`**。名前を `app` にします。
2. `app` → **Settings → Source → Branch**：既定（`main`）から **`production`** に変えます
   （上の「Railway のすべてのサービスを、`main` ではなく `production` ブランチに向けてください」を
   参照）。
3. Railway は `railway.json` を自動で検出します。Dockerfile のビルダー、`/health` のヘルスチェック、
   デプロイ前コマンド（Postgres のマイグレーション、続けて手順 1b の ClickHouse のスキーマを適用）
   です。設定するものはありません。
4. `app` → **Variables**：
   ```
   DATABASE_URL=postgresql://transit:<the POSTGRES_PASSWORD from step 1.5>@${{db.RAILWAY_PRIVATE_DOMAIN}}:5432/transit
   CLICKHOUSE_HOST=${{clickhouse.RAILWAY_PRIVATE_DOMAIN}}
   CLICKHOUSE_PORT=8123
   CLICKHOUSE_USER=transit
   CLICKHOUSE_PASSWORD=<the CLICKHOUSE_PASSWORD from step 1b.3>
   CLICKHOUSE_DATABASE=transit
   CLICKHOUSE_SECURE=false                 # private network, no TLS needed internally
   GEMINI_API_KEY=...
   CRON_SECRET=<openssl rand -hex 32>      # gates POST /internal/cron/ingest, required daily (step 4)
   CHAT_PROVIDERS=gemini                    # add ",openai" (and set OPENAI_API_KEY) for a paid fallback rung
   CORS_ORIGINS=                           # leave EMPTY — SPA + API are same-origin
   ```
   - `PORT` は Railway が自動で注入します。Dockerfile の `--port ${PORT:-8000}` がそれに従います。
     自分では設定しないでください。
   - ログイン方法は、SSO でも下のローカル管理者でも、`SESSION_SIGNING_KEY=<openssl rand -hex 32>`
     が必要です。ログインが有効なのにこれが未設定か開発用の既定値のままだと、起動を拒否します。
   - SSO は任意です。有効にするには、`GOOGLE_/GITHUB_CLIENT_ID/SECRET` の 4 つすべてと
     `ADMIN_EMAILS`、`PUBLIC_BASE_URL=https://<your-railway-domain>` も設定します（4 つのクライア
     ント変数の*一部だけ*の設定は、起動時に拒否されます）。プロバイダー側に
     `https://<domain>/api/auth/{google,github}/callback` のリダイレクト URI を追加します。
     [運用 ▸ 設定](operations.ja.md#設定)を参照してください。
   - `DEFAULT_ADMIN_USERNAME`/`DEFAULT_ADMIN_PASSWORD` は、任意の非常用のローカル管理者ログイン
     です。SSO とは独立していますが、`SESSION_SIGNING_KEY` には依存します。
     [運用 ▸ 設定](operations.ja.md#設定)を参照してください。`DEFAULT_ADMIN_USERNAME` を実際の
     SSO ユーザーのメールアドレスにしないでください。パスワードのローテーションは、Railway の変数
     を書き換えて再デプロイします。
   - `OPS_STATUS_REPO`（[運用 ▸ 設定](operations.ja.md#設定)を参照）は、このサービス自身の
     チェックアウトのパスがコレクターの既定と異なる場合を除き、ここでは要りません。未設定の
     ままだと、管理画面のボードの `github` コレクターのタイルが「unknown」と表示されるだけです。
5. `app` → **Settings → Networking → Generate Domain**。Railway が TLS 付きの
   `https://<something>.up.railway.app` を発行します。これを控えてください。SSO の
   `PUBLIC_BASE_URL` であり、`COLLECTOR_INGEST_URL` の基になります（手順 4）。
6. 初回のデプロイ：実際に引き金を引くために、ここで `main` を `production` に昇格します（下の
   「更新」の節を参照）。デプロイ前の `migrate up` が最初に走ります。**Deploy Logs** で
   `Applied N migration(s).` の行を確認し（マイグレーションの番号の付け方は
   `db/migrations/README.ja.md` を参照。件数は時間とともに増えるので、ここでは特定の範囲を
   示しません）、続けて uvicorn の起動の行を確認します。

スモークテスト：

```bash
curl -fsS https://<your>.up.railway.app/health      # → 200
```

ブラウザでドメインを開くと、SPA が読み込まれます。データが入る（次の手順）までは、どのタブも
空です。Ask は、`GEMINI_API_KEY`/`OPENAI_API_KEY` が有効になれば動きます。

---

## 3. データを読み込む

`migrate up` が作るのはスキーマだけです。取り込むまで DB は空です。

**本番のデータの経路：毎日昇格する、実際に使う経路です。** Oracle Cloud の VM は GTFS-RT を集め
続け（30〜60 秒ごと。事業者ごとにコレクターの `etc/agencies.tsv` で設定）、ポーリングの結果を
`app` に流し、`app` はそれを `updates_live` に保存します（手順 4、「継続的な鮮度」）。cron の
ポーク（手順 4）が、締まった JST の日を 1 日ずつ `updates` に昇格して `analyze` を実行します。
そのため、その日のアーカイブに置き換わるまで、履歴にはコレクターが送ったポーリング、
`COLLECTOR_INGEST_INTERVAL_SEC` ごとに 1 回分が入っています。ストリーミングがなければ、ポークの
たびに取る `ingest_live` のサンプル 1 つだけです。Oracle は、日ごと・事業者ごとのアーカイブの
zip もまとめ、1 日 1 回、S3 互換のオブジェクトストレージ（Cloudflare R2 または AWS S3）に
アップロードします。**Railway の日次のスケジュールジョブ**（手順 4）が、それらを HTTPS で
取得し、プライベートな `clickhouse` と `db` のサービスへ `ingest → analyze_all` を実行します。
ライブの経路が昇格した日は、その日の完全なアーカイブがそろった時点で、それに置き換わります
（`pipeline/archive_replace.py`）。DB が公開されることはなく、Oracle が外部からの接続を受け付ける
こともありません。

最初の読み込みを手で始めるには、手元の Mac から app サービスを通して、プライベートネットワーク
上で実行されるようにします。事業者の時刻表（下記）を読み込んでから、日次のジョブと同じ
コマンドを実行します：

```bash
railway run --service app python gtfs_pipeline.py refresh-static --agency-id <id>
railway run --service app python gtfs_pipeline.py ingest <zips-dir> --agency-id <id>
railway run --service app python gtfs_pipeline.py analyze_all
```

あるいは、日次のジョブ（次の手順）に最初の 1 回を任せても構いません。

**ライブの取得（Oracle なし）。** `ingest_live` は、各事業者の `feed_url` に HTTP GET して
`updates_live` に入れます。呼び出しごとにライブのフィードを 1 回サンプリングするだけなので、
Oracle もバケットも要りませんが、この方法で取った日は、呼び出した回数と同じ密度にしかなり
ません。サンプルが履歴と `agg_*` に届くのは、JST の 0 時を過ぎてから cron のポーク（手順 4）が
その日を昇格したときだけです：

```bash
railway run --service app python gtfs_pipeline.py ingest_live
```

静的 GTFS（停留所名、系統のポリライン、`static_join` の事業者のリアルタイムの行が結び付く
時刻表）は、`ingest` も `ingest_live` も読み込みません。どちらも、静的データが 1 つも読み込まれて
いない `static_join` の事業者を、読み込みも取得もする前に拒否します（終了コード 78。
`pipeline/strategies/__init__.py` の `REQUIRES_STATIC_TIMETABLE`）。`refresh-static`（上記）は、
事業者に設定された取得元から静的データを取得します。すでに手元にある zip を読み込むには：

```bash
railway run --service app python gtfs_pipeline.py load_static <zip-or-dir> --agency-id <id>
```

---

## 4. 日次の ingest ジョブをつなぐ（Railway のスケジュールサービス）

> **どのオブジェクトストアか。Cloudflare R2 を使ってください。** この使い方は、1 回書いて、
> 1 日 1 回読むだけで、プロバイダーをまたぎます（Railway がバケットから取得する）。つまり効いて
> くる費用は*エグレス*で、R2 は**エグレス無料**です（毎日の取得もバックアップの復元もすべて
> 無料。S3 では取得のたびにエグレスの料金がかかります）。S3 互換なので、下の `aws s3` コマンドは
> そのエンドポイントにそのまま使えます。ストレージは GB・月単位の課金で、無料枠が初期の利用を
> まかなえる見込みです。代替は **Backblaze B2** です（ストレージが最安で、Cloudflare へは
> エグレス無料）。生のアーカイブを何か月分も保つことになる場合に向きます。素の AWS S3
> （エグレスの費用）と Wasabi（90 日の最低保存料金）は避けてください。
> **バケットのライフサイクルルールは設定しないでください。** このバケットは、完全な履歴の唯一の
> 置き場所です。VPS の ML レプリカはここから再生し、失われた `updates` の日もここから作り直します。
> `oracle_cloud/v3/bin/prune-r2.sh` が、保存期間の表（`docs/ops-monitoring-deploy.ja.md`、
> 「データの保存期間」）の期限までに絞ります。

本番の ingest は**プロジェクトの内側**、プライベートネットワーク上で動くので、DB は公開されません
（手順 1）。1 日 1 回動いて終了する 3 つ目のサービスを追加します：

1. **+ New → GitHub Repo → 同じ `transit-app`**。名前を `ingest` にします。
2. `ingest` → **Settings → Source → Branch**：既定（`main`）から **`production`** に変えます
   （上の「Railway のすべてのサービスを、`main` ではなく `production` ブランチに向けてください」を
   参照）。
3. `ingest` → **Settings → Build**：Dockerfile のビルダー（`app` と同じイメージ）。
4. `ingest` → **Settings → Deploy → Cron Schedule**：`0 18 * * *`
   （毎日。Oracle のアップロードが終わったあとの時刻を選びます）。
5. `ingest` → **Settings → Deploy → Start Command**：直近 2 つの UTC の日のリアルタイムの
   アーカイブをオブジェクトストレージから取得し、取り込んで analyze します。コレクターは、
   各事業者の日を `rt/<id>/<YYYYMMDD>.tar.gz` としてアップロードします。スケッチです（バケットの
   クライアントに合わせて調整してください。このサービスのために、S3 クライアントと
   `postgresql-client` をイメージの Dockerfile に加える必要があります）：
   ```bash
   export AWS_ACCESS_KEY_ID="$OBJECT_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$OBJECT_STORE_SECRET_ACCESS_KEY"
   for id in $AGENCY_IDS; do
     aws s3 sync "s3://$OBJECT_STORE_BUCKET/rt/$id/" "/tmp/zips/$id" \
       --endpoint-url "$OBJECT_STORE_ENDPOINT" --exclude '*' \
       --include "$(date -u -d '2 days ago' +%Y%m%d).tar.gz" \
       --include "$(date -u -d yesterday +%Y%m%d).tar.gz"
   done
   for id in $AGENCY_IDS; do
     python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id"
   done
   python gtfs_pipeline.py analyze_all
   ```
   `python gtfs_pipeline.py prune-updates` がこのジョブに加わるのは、`analyze_all` のあとで、運用者が
   `docs/ops-monitoring-deploy.ja.md`（「データの保存期間」）の手順で削除をオンにした場合だけです。
   `updates_prune_enabled` もオンでなければ、何も削除しません。
6. `ingest` → **Variables**：`app` と同じ `DATABASE_URL`（プライベートなホスト）と、同じ
   `CLICKHOUSE_*` の変数（手順 2.4）、`OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、バケットの
   読み取り専用のキーのペア `OBJECT_STORE_ACCESS_KEY_ID`/`OBJECT_STORE_SECRET_ACCESS_KEY`、
   `AGENCY_IDS`（`.env.example` を参照）。

> **このジョブが書くのは、締まった JST の日だけです。** アーカイブの名前は UTC の日で、翌日の
> 09:00 JST までを含みます。`ingest` は、行がまだ終わっていない JST の日に入るファイルを
> 飛ばし、その日が締まったあとの実行で読み込みます。アーカイブがバケットに届くのは、その UTC の
> 日が終わったあとだけです。そのため、最新の 1 日だけでなく、直近 2 日分のアーカイブを取得して
> ください。ライブテーブルの昇格の cron（下記）が昇格した日は、その 2 つの UTC の日の
> アーカイブがどちらもフォルダーにそろって初めて置き換わります（その他に何が要るかは
> `pipeline/archive_replace.py` にあります）。

> **`static_join` の事業者の時刻表は、このジョブが動く前に読み込んでおく必要があります。**
> 時刻表が 1 つも読み込まれていない事業者について、`ingest` はそのファイルを 1 つも読まずに
> `EX_CONFIG`（78）で終了します。スケッチには `set -e` がないので、ループは先に進み、その日々は
> 取り込まれません。時刻表を読み込み（手順 3）、それから取得と ingest をやり直してください。

> **時刻表の変更をまたぐバックログには、このループではなく `scripts/catch_up_from_r2.py` が
> 必要です。** `ingest` は、すべての行を、実行時に読み込まれている時刻表に結び付けます。そのため、
> 1 週間分のアーカイブを一度に取り込むと、時刻表の変更より前の日が、変更後の時刻表に結び付いて
> しまいます。このスクリプトは、すべての事業者について、バケットから追いつき処理を計画します。
> 最新の行より後の日を対象にし、より新しい `static/<id>/gtfs_static_YYYYMMDD.zip` は、R2 の
> アーカイブがその日に届いているなら、それが有効になった JST の日に読み込みます（アーカイブの
> 先にある時刻表は、後の実行まで待ちます。規則はスクリプトの docstring にあります）。計画
> （日、時刻表の読み込み、ダウンロードの大きさ）を表示し、`--apply` がなければ何も変えません。
> 拒否する場合は、その docstring に書かれています。同じ `OBJECT_STORE_*`、`DATABASE_URL`、
> `CLICKHOUSE_*` の変数を読み、手元では `make catch-up-from-r2` です。

> **上のスケッチのロック競合は、無視してよいものではありません。** 別の ingest/analyze の
> プロセスが `pipeline.locks` のアドバイザリロックを持っている場合（たとえば、このジョブが手動の
> `POST /internal/cron/ingest` のポークと重なったとき）、`ingest` は `EX_TEMPFAIL`（75）で終了します。
> スケッチには `set -e` がないので、失敗した繰り返しは握りつぶされ、ループは自動的に次の `$id` へ
> 進みます。`scripts/fetch_and_ingest.sh` が終了コード 75 のときに明示的に `continue` するのと
> 同じ結果です。`ingest` は、ある日を 1 つのソースにできなかったとき
> （`pipeline/archive_replace.py`）にも 75 で終了します。同じアーカイブでやり直せば解消します。
> 再試行を使い切ると、その日は両方のソースを持ったままになり、`analyze_all` はその日を二重に
> 数えます。あとの ingest が、フォルダーにその日が含まれる形で実行され、解消するまでです。
> ただし、そのスクリプトの手元での再生と違い、このジョブの `/tmp/zips` は**使い捨て**の計算
> リソース上にあり、バケットからの取得は**2 日間の窓**（実行前の 2 つの UTC の日）です。飛ばされた
> 事業者の新しいほうの日は次の実行でもう一度取得されますが、古いほうの日は窓から外れ、このジョブの
> 以後の実行がもう一度取得することはありません。アーカイブはバケットに残るので、手動で取得して
> `ingest` するしか回復の方法がありません。終了コード 75 は、このループで一時的だと分かって
> いる唯一の失敗なので、「次のスケジュールの実行」での回復に頼らず、各 `ingest` の呼び出しを、
> 短く回数を決めた再試行で包んでください（このジョブの実行中は、アーカイブはまだ手元にあります）。
> たとえば：
> ```bash
> for id in $AGENCY_IDS; do
>   for attempt in 1 2 3; do
>     python gtfs_pipeline.py ingest "/tmp/zips/$id" --agency-id "$id" && break
>     code=$?
>     [ "$code" -eq 75 ] || { exit "$code"; }
>     sleep 60
>   done
> done
> ```

> **必須：ライブテーブルの昇格の cron。** `updates_live`（今日と今後の観測）は、
> `POST /internal/cron/ingest` が実行するスイープ（管理画面の ingest の実行と、事業者ごとの
> 再集計/まとめて更新が、必要に応じてこれを実行します）を除いて、`updates`（履歴であり、
> `agg_*` の元）にコピーされることがなく、ClickHouse の TTL は、各日を取得の 3 日後に
> `updates_live` から削除します。このエンドポイントを叩くものがなければ、ある日が履歴にならない
> まま、気づかれずに終わります。**デプロイの前に、外部のスケジューラーが実際にこれを呼んで
> いることを確かめてください。** アプリ自身はこれを設定しません。すでに動いているサンプリングの
> 周期（次の注意を参照）に加えて、JST の 0 時のあとに少なくとも 1 日 1 回は叩いてください。
> 0 時の隙間を、次の定期的な実行を待たずに早く閉じるために、00:05 JST（UTC の `15:05`）に
> 叩く設定を追加します。各呼び出しは、`X-Cron-Secret` ヘッダーの `CRON_SECRET` で守られ、
> 事業者ごとに `ingest_live` → `promote_closed_days` → `analyze` を実行します：
> ```bash
> curl -X POST "https://<api-host>/internal/cron/ingest" \
>   -H "X-Cron-Secret: $CRON_SECRET"
> ```
> 00:05 JST のポークの cron 式：`5 15 * * *`（UTC）。
>
> **必須：運行時間内の 1 回のポーク。** 同じスイープは、各事業者の RT のフィールドカバレッジの
> 判定が失効する前に更新します（`docs/features/admin-control-room.md`、
> "RT field-coverage verdicts" を参照）。プローブするのは、事業者の現地時間の 07:00〜20:00 の間
> だけなので、ポークが 00:05 の 1 回しかないデプロイでは、何も更新されません。判定が失効すると、
> その事業者では、運行率、滞留と走行、ダイヤ適合、運行間隔の質が空欄に
> なります。午前の遅い時間に、1 日 1 回のポークを加えてください。たとえば 10:00 JST：
> `0 1 * * *`（UTC）。1 日を通してすでにポークしているデプロイには、これ以上は要りません。
> 更新は、`python gtfs_pipeline.py reprobe_rt_coverage` として独自のスケジュールでも実行できます。
> 事業者のプローブが `error` で閉じたとき（フィードを取得できなかった、GTFS-RT のフィードでは
> なかった、または判定を書き込めなかった）、これは 1 で終了します。
>
> **コレクターのストリーミングがない場合。** このエンドポイントが、RT のデータが
> `updates_live` に届く唯一の方法になるので、もっと短い間隔でポークしてください。ポークのたびに
> `ingest_live` のサンプルを 1 つ取り、その日が得る履歴はそのサンプルがすべてです。昇格は、
> アーカイブを取り込める前に各日を確定させてしまうからです。密な履歴にするには、コレクターから
> ストリームしてください（次の注意）。

> **継続的な鮮度（任意。日次のバッチによる RT の遅れをなくします）。** 上のすべては、RT の
> データを 1 日 1 回入れます。Oracle のコレクターの VM がすでに動いているなら、そのポーラーは、
> 成功した protobuf のポーリングのたびに、`app` の ClickHouse へ直接ストリームできます。
> `COLLECTOR_INGEST_URL`/`COLLECTOR_INGEST_SECRET` の正確な設定は、
> `docs/ops-monitoring-deploy.ja.md` ▸ 「アプリへの送信」を参照してください。
> `COLLECTOR_INGEST_URL` を `app` の公開ドメイン（手順 2.5）に `/internal/collector` を加えた
> ものにし、共有の `COLLECTOR_INGEST_SECRET` を Oracle と `app` の両方に作り、Oracle のポーラーの
> ユニットを再起動します。すると cron のポーク（上記）が、コレクターが送ったものから、
> 締まった JST の日を 1 日ずつ昇格します。ポーリングは `COLLECTOR_INGEST_INTERVAL_SEC`
> （既定 300 秒）ごとに 1 回です。日次のバッチジョブが、すべてのポーリングを持つ自分のアーカイブで
> それを置き換えるまで続きます。

---

## 5. 独自ドメイン（任意）

1. ドメインを取得します。
2. Railway の `app` → **Settings → Networking → Custom Domain** → ドメインを入力します。
3. Railway が示す CNAME を、レジストラーに追加します。DNS が解決されると、TLS は自動で発行
   されます。
4. SSO を使っている場合は、app の Variables で `PUBLIC_BASE_URL=https://<your-domain>` を設定し、
   新しいコールバック URI を Google/GitHub に追加します。（ingest のジョブはプライベート
   ネットワークで DB と話すので、ドメインの変更の影響を受けません。）

---

## 6. 更新: `main` を `production` に昇格する

`main` にプッシュしても、何もデプロイ**されません**。すべての Railway サービスが `production`
を監視しているからです（上の手順 1.3 / 2.2 / 4.2）。デプロイが起きるのは、レビュー済みの `main`
のコミットを意図して昇格したときだけです：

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

昇格は、それ自体が 1 つのコミットで、`main` のツリーと、`production` と `main` の 2 つの親を
持ちます。`origin/main` をそのまま `production` にプッシュすることは拒否されます。`production` は、
`main` にない過去の昇格コミットをすでに持っているからです。`main` を親にすれば、次の昇格は、
前回昇格したコミットから始まります。昇格をスカッシュしないでください。スカッシュすると
`production` の親が古い `main` のコミット 1 つだけになり、次の昇格で、どちらの側も変えていない
ファイルの競合が報告されます。

（最初の昇格：以前の `deploy-*` タグがまだないので、`git diff` の手順は飛ばし、昇格する前に
`git log` で `main` の履歴を確認します。`production` ブランチがまだなければ、
`git push origin origin/main:production` で作られます。）

手順 2 の前に、差分が、すでに本番のデータを持つテーブルにインデックスを作るマイグレーションを
加えている場合は、先に作っておきます。`migrate up` はインデックスをトランザクション内で作る
ので、作り終わるまでそのテーブルへの書き込みが止まります。`scripts/prebuild_indexes_concurrently.sql`
を、手順 7 のバックアップと同じプライベートな経路で、本番のデータベースに `psql -f` で実行します。
それは `CONCURRENTLY` で作り、マイグレーションがすでに適用済みのものは飛ばします。実行後、
ヘッダーの説明どおりに、無効なインデックスがないか確認します。

Railway は、`production` が今指しているものからリビルドし、（デプロイ前に）`migrate up` を実行し、
`/health` が通ったら新しいリリースに切り替えます。`db` サービスが再デプロイされるのは、その昇格で
`db/Dockerfile` 自体が変わったときだけです。そのボリュームは、アプリのデプロイをまたいで残ります。

---

## 7. バックアップ

Railway には pg_dump のスケジューラーが組み込まれておらず、DB はプライベートです。そのため
バックアップも、公開された接続は使わず、プロジェクトの**内側**で動かします。

```bash
# one-off / manual, through the private network
railway run --service db pg_dump -U transit transit | gzip > transit-$(date +%F).sql.gz
```

自動化するには、4 つ目のスケジュールサービス（手順 4 の `ingest` と同じ形）を追加し、その開始
コマンドで、ダンプしてバックアップ用のバケットにアップロードします。これはアーカイブのバケット
ではありません。アーカイブのキーは読み取り専用ですが、こちらのキーは書き込めます。アーカイブの
バケットにライフサイクルルールはありません（手順 4）が、バックアップ用のバケットには、古い
ダンプを期限切れにする独自のライフサイクルルールがあります。サービスに、`.env.example` が挙げる
`BACKUP_STORE_*` の変数を与えます：

```bash
set -o pipefail  # a failed pg_dump must fail the job, not upload an empty dump
export AWS_ACCESS_KEY_ID="$BACKUP_STORE_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$BACKUP_STORE_SECRET_ACCESS_KEY"
pg_dump "$DATABASE_URL" | gzip | \
  aws s3 cp - "s3://$BACKUP_STORE_BUCKET/backups/transit-$(date -u +%F).sql.gz" \
  --endpoint-url "$BACKUP_STORE_ENDPOINT"
```

デモのデータだけなら、まったく不要です。

---

## トラブルシューティング

| 症状 | 確認すること |
|------|--------------|
| 再デプロイのあと DB が空 | `db` サービスの `/var/lib/postgresql/data` にボリュームがマウントされていません（手順 1.6）。 |
| アプリのヘルスチェックが失敗する | Deploy Logs を確認します。たいていは `DATABASE_URL` が誤っています（プライベートなホストは `${{db.RAILWAY_PRIVATE_DOMAIN}}` を解決でき、ポートは `5432` である必要があります）。 |
| Ask が "No AI provider is configured." と答える | `CHAT_PROVIDERS` のどのプロバイダーにもキーが設定されていません。アプリは動きますが、LLM による Ask はオフです。 |
| db への `connection refused` | `db` サービスが初回の起動を終えていないか、プライベートではなく公開のドメインを使っています。 |
| マイグレーションが実行されなかった | `railway.json` の `preDeployCommand` があり、サービスがそれを取り込んでいることを確認します（Settings → Deploy）。 |
| `POST /internal/cron/ingest` が 401 / 503 を返す | 401：呼び出し側の `X-Cron-Secret` ヘッダーが、`app` の Variables の `CRON_SECRET` と一致しません。503：`app` で `CRON_SECRET` が未設定です。 |
| 再デプロイのあとの初回の起動が遅い / `/health` がタイムアウトする | まず、そのデプロイの `PUBLISH_IMAGE`/`CREATE_CONTAINER` の所要時間を確認します。大きなイメージは、プロセスが始まる前に、ランタイムのホストへ取得するのに実際に時間がかかり、それはアプリ自身の動作とは関係ありません。 |
| 誰もログインできない（Google/GitHub の OAuth が停止） | 閲覧者は影響を受けません。閲覧者向けのページはすべて、ログインしていなくても使えます。管理画面に入るには、`/login` で、非常用の `DEFAULT_ADMIN_USERNAME`/`DEFAULT_ADMIN_PASSWORD` のアカウントでログインします。まさにこのために、この 2 つの変数を本番で設定したままにしておいてください。 |
