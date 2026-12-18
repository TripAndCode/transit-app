# コレクターとデータの保存期間の運用

[English](ops-monitoring-deploy.md) | 日本語

すべてのフィードをポーリングして Cloudflare R2 にアーカイブする Oracle のコレクターと、各ストアがデータを保つ期間の運用手順です。各スクリプトの詳細は、冒頭のコメントにあります。セットアップ、コマンド、設定は[運用](operations.ja.md)にあります。

## Oracle のコレクター

コレクターは Oracle Cloud の VM の `/home/opc/collector` で、`oracle_cloud/v3/` から動きます。各事業者の GTFS-RT TripUpdates をポーリングし、静的 GTFS の zip を取得して、どちらも日ごとに整理し、R2 にミラーします。それ以外はすべて R2 から作り直せます。

### 動いているもの

`etc/agencies.tsv` に事業者を 1 行ずつ、タブ区切りで並べます。
`id, name, interval_sec, feed_url, static_url, ping_url`

- `rt-poller@<id>`（systemd）は、1 行の `feed_url` を `interval_sec` ごとにポーリングし、`data/<id>/rt/<UTCDAY>/TripUpdate_HHMMSS.pb` に書き、成功のたびに（最大でも 5 分に 1 回）`ping_url` を呼びます。
- `vp-poller@<id>` は VehiclePositions をアーカイブします（[後述](#vehiclepositions-のアーカイブ)）。
- 残りは cron が `crontab.snippet` から、Asia/Tokyo の時刻で実行します。

| 時刻（JST） | ジョブ | 内容 |
|---|---|---|
| 毎日 09:00 | `static-fetch.sh` | 各 `static_url` を取得し、変わったときだけ zip を残す |
| 毎日 09:05 | `rotate-day.sh` | 閉じた UTC の日ごとに `rt/` と `vp/` を tar にまとめる |
| 毎日 09:10 | `sync-r2.sh` | `data/<id>/{rt,vp,static}` を R2 にミラーする |
| 毎日 09:15 | `verify-r2.sh` | R2 を一覧し、鮮度とバイト数を確認する |
| 毎日 09:20 | `spool-cleanup.sh` | R2 が確認したローカルのアーカイブを削除する |
| 日曜 09:30 | `prune.sh` | ローカルのスプールを古い順に削除する |
| 日曜 09:35 | `prune-r2.sh` | R2 を古い順に削除する |
| 日曜 09:40 | `reconcile-r2.sh` | 名簿のどの行にも当てはまらない R2 のオブジェクトを報告する |
| 30 分ごと | `health-check.sh` | すべての出力の鮮度を確認して通知する |

`cron-wrap.sh` は、`health-check.sh` 以外のすべてのジョブを包みます（[アラート](#アラート)）。

### インストールと更新

初回のインストールの前に、healthchecks.io でチェックを作ります。名簿の行ごとに `ping_url` 用に 1 つ（周期 10 分、猶予 5 分）、さらに `ALERT_PING_URL` 用の「collector health」（周期 1 時間、猶予 30 分）です。

日次のジョブが `bin/` から動く 09:00〜09:45（JST）を避けて、ファイルをコピーします。

```bash
KEY=~/.ssh/<key>; VM=opc@<oci-public-ip>
ssh -i $KEY $VM 'mkdir -p /home/opc/collector/{etc,bin,data}'
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/rt-poller@.service oracle_cloud/v3/logrotate-collector.conf oracle_cloud/v3/crontab.snippet $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'
```

名簿は初回のインストールのときだけコピーし、`FILL-ME` の ping URL を置き換えます。更新でコピーすると、稼働中の名簿を上書きしてしまいます。

```bash
scp -i $KEY oracle_cloud/v3/etc/agencies.tsv.example $VM:/home/opc/collector/etc/agencies.tsv
```

VM では、ユニットとログのローテーションを入れます。

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo cp /home/opc/logrotate-collector.conf /etc/logrotate.d/collector
sudo systemctl daemon-reload
```

cron は `~/.bashrc` を読まないので、設定は `/etc/environment` に書きます。4 つの `OBJECT_STORE_*`、`SPOOL_DISK_BUDGET_BYTES`（`spool-cleanup.sh` が必須とする）、`ALERT_PING_URL`、任意で `CRON_ALERT_PING_URL`、ポーラーがアプリに送るなら `COLLECTOR_INGEST_*` です。ユニットはこのファイルを読みますが、自分で足した cron のジョブは、自分でこれを読み込む必要があります。

crontab はすぐに有効になり、入れると全体が置き換わります。先に値を設定し、バックアップを取ってください。

```bash
crontab -l > /tmp/crontab.backup.$(date +%s)
crontab /home/opc/crontab.snippet
sudo systemctl enable --now rt-poller@1 rt-poller@8 rt-poller@9 rt-poller@10
```

新しい `bin/` をコピーしたら、ポーラーを再起動します（`sudo systemctl restart
'rt-poller@*'`）。翌朝、`/home/opc/collector/cron.log` を確認します。

手元のマシンでは、`.env` の `COLLECTOR_DATA_DIR` により、`make fetch` が VM に残るアーカイブをコピーできます。`spool-cleanup.sh` は R2 が確認したアーカイブから削除するので、両者の件数は一致しません。

### 青森の静的データ

事業者 1（青森）には静的 zip の URL がありません。`static_url` は空で、VM は取得しません。新しい時刻表は、`poetry run python gtfs_pipeline.py refresh-static --agency-id 1` か、管理画面の事業者のページの再読み込みからだけ入ります。`make fetch-ingest` は更新しません。

### 日次の R2 同期、検証、片付け、削除

`sync-r2.sh` は成功すると `.sync-r2.last-ok` を書きます。これがすべての削除の整合ゲートで、`prune.sh`、`prune-r2.sh`、`reconcile-r2.sh --execute` は、これが `SYNC_R2_MAX_STALE_DAYS`（既定 3）より新しくなければ 65 で終了します。

- `verify-r2.sh` は、実行中の同期を待ち（`VERIFY_R2_SYNC_WAIT_SECONDS`、既定 1 時間を超えたら異常）、R2 の一覧とローカルのディスクを比べます。
- `spool-cleanup.sh` は、R2 が同じバイト数を一覧したアーカイブを削除します。アップロードが途中のものは再試行のために残します。残りが `SPOOL_DISK_BUDGET_BYTES` を超えると失敗し、それ以上は削除しません。
- `spool-cleanup.sh` と `prune.sh` は、実行中の同期のロックを待ちます。`SPOOL_CLEANUP_SYNC_WAIT_SECONDS` か `PRUNE_SYNC_WAIT_SECONDS`（どちらも 1 時間）を過ぎると、何も削除せずに失敗します。
- `prune-r2.sh` は、[データの保存期間](#データの保存期間)にある R2 の期間を、名簿にある ID についてだけ守ります。`reconcile-r2.sh` は、`agencies.tsv` にない ID の下にあるオブジェクトや、命名規則（`rt/<id>/<YYYYMMDD>.tar.gz`、`vp/<id>/<YYYYMMDD>.tar.gz`、`static/<id>/gtfs_static_<YYYYMMDD>.zip`）に合わないものを指摘します。報告するだけで、削除するには手で `--execute` を付けて再実行します。

### アプリへの送信

各ポーラーは、成功した protobuf を `COLLECTOR_INGEST_INTERVAL_SEC`（既定 300）ごとに API へ送れます。両側に同じシークレットを設定し、コレクターには API のコレクター用ベースパスを `/updates` を付けずに指定します。

```bash
# API environment
COLLECTOR_INGEST_SECRET=<generate-a-long-random-secret>

# Oracle /etc/environment
COLLECTOR_INGEST_URL=https://<api-host>/internal/collector
COLLECTOR_INGEST_SECRET=<same-secret>
```

そのあとポーラーを再起動します。2xx は、その取得が `updates` ではなく `updates_live` に届いたことを意味します。日次の昇格（`POST /internal/cron/ingest`）が、閉じた JST の日を `updates` にコピーします。送信に失敗してもログに残るだけで、ポーリングは続きます。

### アラート

`health-check.sh` と `cron-wrap.sh` は、事業者ごとのチェックでは見えないもの、つまり静的データの取得、R2 へのミラー、空の出力、一度も起動していない事業者を見ます。どちらも「collector health」のチェックに報告します（`/etc/environment` の `ALERT_PING_URL=https://hc-ping.com/<uuid>`）。

- `cron-wrap.sh` は、ジョブが失敗すると、終了ステータスと出力の末尾を付けて `<url>/fail` を呼びます。`CRON_ALERT_PING_URL` を設定するとそちらに報告します。そのチェックには正常通知を送るものがないので、無音を失敗とみなさないよう長い周期にし、直したら素の URL を手で呼びます。
- `health-check.sh` は包まずに動きます。すべて新しければ素の URL を、そうでなければ理由を付けて `<url>/fail` を呼びます。しきい値は `/etc/environment` で上書きでき、既定値はスクリプトにあります。
- `ALERT_PING_URL` が未設定なら、コレクターはログに書くだけです。

頼りにする前に `health-check.sh` を手で実行してください。終了コードは 0 になるはずです。

### VehiclePositions のアーカイブ

アプリの遅延の値は TripUpdates の予測です。コレクターは VehiclePositions もアーカイブし、観測した通過を作り直して予測を突き合わせます（[予測の検証](features/prediction-validation.ja.md)）。アプリがこれを取り込むことはありません。その検証をやめるときにだけ、[止める](#止める)を実行します。

- `vp-poller.sh` は `data/<id>/vp/<UTCDAY>/VehiclePosition_HHMMSS.pb` に書き、アプリには送りません。R2 には `vp/<id>/<YYYYMMDD>.tar.gz` があります。
- 日のまとめ、同期、スプールの片付け、`prune.sh` は `data/*/vp` を `rt/` と同じに扱うので、`vp/` のアップロードが失敗すると同期のマーカーが書かれません。`health-check.sh` と `verify-r2.sh` は、`etc/vehicle_positions.tsv` にあるフィードだけを見ます。

#### 有効にする

`etc/vehicle_positions.tsv` にフィードを並べます（`id, name, interval, url`、タブ区切り）。どの id も `agencies.tsv` の行にもある必要があります。ファイルがなければ何も動きません。09:00〜09:45（JST）を避けてコピーし、ユニットを入れます。

```bash
# from the workstation's repo root (KEY and VM as in Install or update):
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/etc/vehicle_positions.tsv.example $VM:/home/opc/collector/etc/vehicle_positions.tsv
scp -i $KEY oracle_cloud/v3/vp-poller@.service $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'

# on the VM
sudo cp /home/opc/vp-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vp-poller@8 vp-poller@9 vp-poller@10
journalctl -u vp-poller@8 -n 5    # expect "OK VehiclePosition_HHMMSS.pb" lines
```

各行にタブが 4 つあること、その URL が本文付きで 200 を返すことを確認します。ユニットは、その行と同じ作業のうちに有効にしてください。`health-check.sh` は、一覧にあるのに `vp/` のディレクトリがないフィードを通知するからです。

#### 止める

`health-check.sh` が通知する前に、ポーラーを止めて行を削除します。

```bash
sudo systemctl disable --now vp-poller@8 vp-poller@9 vp-poller@10
rm /home/opc/collector/etc/vehicle_positions.tsv
```

次の cron の実行で、最後の途中の日がアップロードされ、R2 が確認したローカルのコピーが解放されます。そのあと空のディレクトリを削除します。残すと `sync-r2.sh` が同期を続けます（未確認の日が残るディレクトリは `rmdir` が拒否します）。

```bash
rmdir /home/opc/collector/data/8/vp /home/opc/collector/data/9/vp /home/opc/collector/data/10/vp
```

アーカイブは R2 に残ります。

## データの保存期間

この表が、各ストアがデータを保つ期間を述べる唯一の場所です。期間を変えるときは、この表と、それを守る側を一緒に変えます。

| ストア | 期間 | 守る場所 | 設定 |
|---|---|---|---|
| R2 `rt/<id>/`（GTFS-RT の生アーカイブ） | 1,825 days | `oracle_cloud/v3/bin/prune-r2.sh` | `R2_RT_RETENTION_DAYS` |
| R2 `static/<id>/`（静的 GTFS の zip） | 3,650 days; 各事業者の現在の時刻表は常に残す | `prune-r2.sh` | `R2_STATIC_RETENTION_DAYS` |
| R2 `vp/<id>/`（VehiclePositions のアーカイブ） | 180 days | `prune-r2.sh` | `R2_VP_RETENTION_DAYS` |
| Oracle のコレクターのスプール | RT と VP は 90 日、静的は 365 日。R2 がコピーを確認すると、多くのファイルはもっと早く消える | `prune.sh`、`spool-cleanup.sh` | `RETENTION_DAYS`、`STATIC_RETENTION_DAYS` |
| ClickHouse `updates`（本番） | 削除が無効（既定）の間は全日。有効なら 400 days で、UTC の月単位で削除し、日付がすべて集計済みでない月は削除しない（後述） | `gtfs_pipeline.py prune-updates`（`pipeline/retention.py`） | `--days`（既定 400、定数 `UPDATES_RETENTION_DAYS`）。スイッチ `updates_prune_enabled` |
| ClickHouse `updates_live` | 3 日 | テーブルの TTL | なし |
| ClickHouse `updates_filed`、`updates_filed_dates` | `updates` がまだ持つ日付。日付の台帳は無期限 | `pipeline/refiled.py` | なし |
| ClickHouse `updates`（VPS の ML レプリカ） | 同期した全日。ディスクの空きが要るまで | 手で削る（`docs/features/ml-forecast.md` の「Trimming it」） | なし |
| Postgres `agg_*` と、下の 1 つを除く ClickHouse の集計 | 無期限。analyze は事業者の保存の下限より前の日を作り直さない（後述） | なし | なし |
| Postgres `agg_route_forecast_ml`（公開した ML の予測） | 各サービス日から 14 日 | `pipeline/ml_forecast_ingest.py`（定数 `FORECAST_ML_RETENTION_DAYS`） | なし |

個人データとログについてプライバシーポリシーが定める期間は `pipeline/retention.py` にあり、API が毎日適用します。

### 保存の下限と `updates` の削除

事業者には**保存の下限**を設けられます。常に月の初日です（`pipeline.retention.retention_floor`）。それより前の日付はすべて確定です。

- どの analyze も、それより前の集計を作り直しません。Postgres も ClickHouse も、フィードの品質のスコアカードも同じです。方法を変えても、作り直すのは下限以降の日だけで、古い集計は当時の方法のまま残ります（`updates_pruned_months.method_version`）。下限より前に及ぶレポートは、そのスタンプにそれを明記します。
- 下限より前に後から届いた行は集計されず、そこでの ClickHouse と Postgres の食い違いも修復されません。`scripts/ch_agg_parity.py` は、そのような事業者の履歴のチェックを飛ばします。

下限は `updates_pruned_months` から決まり、これに書き込むのは実際の削除だけです。スイッチを切っても、すべての下限は残ります。

`prune-updates` が UTC の月を削除するのは、その月が期間をすべて過ぎていて、その月に行を持つすべての事業者が `pipeline.retention.plan_updates_prune` の保留条件を満たすときだけです。削除すると、下限は翌々月の初日になります。1 月を削除すれば 3 月 1 日です。ドライランで、各月が何で保留されているかが分かります。保留条件の 1 つはどの事業者にも属しません。新しい下限の前日の観測は、下限の日の 08:00（JST）まで届くので、短い `--days` でしか当たらず、時間が解消します。ほかの保留条件はそれぞれ事業者を名指しします。

- `analyze_all` が一度も訪れない事業者（論理削除済み、または `agencies` の行がない）
- その月に、集計のないサービス日がある
- 新しい下限までの日付で、台帳が `updates` と合わなくなっている
- Postgres と食い違う ClickHouse の集計
- analyze がまだ適用していない、時刻表またはビルダーの変更

事業者を analyze すれば、最初の 2 つを除いて保留が解消します。その 2 つは、行を残すか削除するかを決めます。

どれかの事業者に下限ができると、デプロイのたびに動く `migrate up` は、再構築できる集計のデータを失う未適用のマイグレーション（`db.migrate.data_losing_tables`）を拒否して何も適用せず、オーナーがデプロイの環境で `--allow-destructive-up VERSION` か `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2` を指定するまで止まります。`migrate down` には `--force-destructive` が必要です。最初に下限を記録する削除は、デプロイと重ならないようにします。

ライブの読み取りは、スキャンの前後で下限を確認します（`pipeline.retained_reads`）。そのため、削除で失われた行を欠いた答えを返したり、キャッシュしたりしません。削除を行う実行は、新しい下限を記録し、最初の削除の前に `LIVE_REQUEST_DRAIN_SECONDS` だけ待ち、対象の事業者の取り込みロックを握ります。そのロックに当たった analyze や昇格は、待たされずに断られ、日次の処理がロックを握っていると `prune-updates` は終了します。日次の処理を避けて予定します。スタンドアロンのポーラーなら 00:00 と 09:00（JST）の少し後、Railway のポークなら 00:05（JST）です。

途中で失敗した実行は `pipeline_runs` に `retention` の行を残します。記録された下限は有効なままで（`updates_pruned_months` の `dropped_at` は空）、次の実行がその月を削除します。

本番で削除を有効にするには（`standalone` の Compose プロファイル。[デプロイ手順](deploy-standalone.md)を参照）。

1. 最新のビルドで動かします（手順の第 7 章）。
2. ホストの crontab に `prune-updates` を足します。ポーラーの日次の処理と夜間のバックアップを避けます。この行がなければ、スイッチを入れても何も削除されません。

   ```cron
   30 5 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py prune-updates >>"$HOME/transit-prune.log" 2>&1
   ```

3. `docker compose --profile standalone exec app python gtfs_pipeline.py
   prune-updates --dry-run` を実行します。スイッチの状態にかかわらず何も書かず、削除する月とその下限、残す月とそれを残す事業者と日付を一覧にします。名前が挙がった事業者は、先に analyze します。
4. `/admin/flags` で `updates_prune_enabled` を有効にするか、`.env` に `UPDATES_PRUNE_ENABLED=true` を設定して `docker compose --profile
   standalone up -d app` を実行します。
5. 最初の実行のあと、ボードでその `retention` の行を確認し、`updates_pruned_months` の行に `dropped_at` が入っていることを確かめます。

Railway では、アーカイブの取り込みジョブの `analyze_all` の後に `python gtfs_pipeline.py prune-updates` を足します（[deploy-railway.ja.md](deploy-railway.ja.md)の「コレクターがフィードを R2 にアーカイブするなら」）。先に、そのジョブが `ALTER TABLE updates DELETE` を実行していないことを確かめてください。DELETE は下限を設定しないので、次の analyze が、消された行の集計を消してしまいます。

削除した月の行は、R2 からのリプレイでしか戻せません。その月の集計には、リプレイは不要です。
