# db/migrations

[English](README.md) | 日本語

Postgres のスキーマを、素の SQL のマイグレーションとして置いています。追加するとき、またはロールバックするときに読んでください。

`gtfs_pipeline.py migrate up|down` が適用します（`make migrate`。`make migrate-down` は `CONFIRM=1` が要り、`TARGET=<version>` を受け付けます）。デプロイでは `schema-up` が走り、マイグレーションを適用してから `db/clickhouse/schema.sql` を適用し直します。ClickHouse にはマイグレーションの連なりがないためです。

各マイグレーションは `NNNN_name.up.sql` と `NNNN_name.down.sql` の 2 ファイルで 1 組です。バージョンはゼロ埋めの 4 桁で、増えていきます。未適用の up ファイルを順に、1 つずつ別のトランザクションで適用します。

## 番号の付け方

新しいマイグレーションは、ディスク上で最大の番号より 1 つ大きい番号にします。2 つのブランチが同じ番号を取ったら、マージ前に、あとからマージする組の番号を振り直します。マージ済みの番号は変えません。

## up と down の対応

up ファイルには必ず down ファイルが要ります。元に戻せないものでも、何もしない down を置きます。マージ済みのマイグレーションの内容を変えたいときは、新しいマイグレーションを足します。マージ済みのファイルを編集すると、適用済みのデータベースは古い定義のまま、新しいデータベースは新しい定義になります。

## `-- DESTRUCTIVE` マーカー

データを失う down ファイルは、ヘッダーに `-- DESTRUCTIVE` で始まる行を置き、そのあとに失うものを書きます。

`migrate down` は、マーカー付きのファイルを `--force-destructive` なしでは拒みます。フラグ 1 つで、`--target` までのマーカー付きすべてが通ります。フラグがなければ、範囲内の何も実行しません。

`tests/unit/test_migration_destructive_markers.py` は、テーブルや列を削除する、または行を削除する down ファイルにマーカーを求めます。ただし analyze が全体を作り直すテーブルは除きます。判定する `db.migrate.data_losing_tables` が知っているのは、docstring に挙げた文の形だけです。ほかの形でデータを失うときは、行を手で書きます。`scripts/dev_upgrade.py` は、同じ判定を未適用の up ファイルに使います。

## 保存の下限があるデータベースの場合

`updates` の削除が一度でもデータを落としたデータベースでは、次のとおりです。

- `migrate down` は、判定に引っかかるファイルを、マーカーの有無にかかわらず `--force-destructive` なしでは拒みます。
- `migrate up` は、引っかかる未適用の up ファイルを所有者が指名するまで、何も適用しません。指名は `--allow-destructive-up` か `MIGRATE_ALLOW_DESTRUCTIVE_UP` で行います。

[保存の下限と `updates` の削除](../../docs/ops-monitoring-deploy.ja.md#保存の下限と-updates-の削除)を参照してください。

## ここでは `CONCURRENTLY` は使えません

マイグレーションはすべてトランザクションの中で動き、`CREATE INDEX CONCURRENTLY` はその中では動きません。マイグレーションには、ふつうの `CREATE INDEX IF NOT EXISTS` を残します。すでにある大きなテーブルのインデックスは `scripts/prebuild_indexes_concurrently.sql` に加えます。リリースの前にこれが `CONCURRENTLY` で作るので、マイグレーションは作成を飛ばします。実行のしかたは、ファイルの先頭にあります。

## `0053` より前のリリースとの互換性

`0062_hash_tokens_legacy_compat` は、`0053_hash_tokens` より古いリリースを、ハッシュ化した `sessions` テーブルでも動かし続けます。トリガーが、生の `sid` だけの挿入から `sid_hash` を作り、`idx_sessions_sid` が生の列に索引を張ります。そのようなリリースが動き得る間は、ロールバックのあとも含めて必要です。

トリガー、その関数、インデックスは、生の `sid` 列より前か、同じマイグレーションで削除します。関数は `NEW.sid` を読むので、列を先に削除すると、`sessions` へのすべての挿入が失敗します。

## フォローアップ：生の `sessions.sid` 列を削除する

`0053_hash_tokens` は、ロールバックしても古いセッションが動くように、`sessions.sid` を NULL 可のまま残しました。新しい行ではこの列は NULL です。

生の値を持つ行がすべて `expires_at` を過ぎたら、マイグレーションで列を削除できます。停止中のユーザーのセッションも数えます。停止を解除すると復活するためです。`make check-hash-token-cleanup` は `DATABASE_URL` を読むだけの確認です。列が残っていて、有効な行に生の値がないとき、ゼロ以外で終了します。
