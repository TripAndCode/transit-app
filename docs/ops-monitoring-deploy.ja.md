# コレクターとデータの保存期間の運用

[English](ops-monitoring-deploy.md) | 日本語

この文書は 2 つのことの手順書です。Oracle のコレクターは、すべてのフィードをポーリングして
Cloudflare R2 にアーカイブします。保存期間は、各ストアがデータをどれだけ保つかを決めます。
スクリプトやユニットファイルに固有の詳細は、それぞれの先頭のコメントにあります。この文書は
それらの順序と、複数のファイルにまたがる事実を書きます。

## Oracle のコレクター

コレクターは Oracle Cloud の VM 上の `/home/opc/collector` で、`oracle_cloud/v3/` のファイル
から動きます。スクリプトのテストは `oracle_cloud/v3/tests/` にあります。各事業者の GTFS-RT
TripUpdates をポーリングし、静的 GTFS の zip を取得し、両方を日ごとに保存して R2 に写します。
ほかのすべては、この R2 から作り直します。

### 動いているもの

`etc/agencies.tsv` は事業者を 1 行に 1 つ、タブ区切りで並べます：
`id, name, interval_sec, feed_url, static_url, ping_url`。

- `rt-poller@<id>`（systemd、`rt-poller@.service`）は、1 行の `feed_url` を `interval_sec`
  ごとにポーリングし、`data/<id>/rt/<UTCDAY>/TripUpdate_HHMMSS.pb` に書きます。取得に成功すると、
  その行の `ping_url` に ping します。ping は多くても 5 分に 1 回です。
- `vp-poller@<id>` は、`etc/vehicle_positions.tsv` にあるフィードの VehiclePositions を
  アーカイブします（[VehiclePositions のアーカイブ](#vehiclepositions-のアーカイブ)）。
- 残りは cron が `crontab.snippet` から、Asia/Tokyo の時刻で動かします：

| 時刻（JST） | ジョブ | 内容 |
|---|---|---|
| 毎日 09:00 | `static-fetch.sh` | 各行の `static_url` を取得し、内容が変わったときだけ zip を保存 |
| 毎日 09:05 | `rotate-day.sh` | `rt/` と `vp/` の締まった UTC の日を、それぞれ tar にまとめる |
| 毎日 09:10 | `sync-r2.sh` | `data/<id>/{rt,vp,static}` を R2 に写す |
| 毎日 09:15 | `verify-r2.sh` | R2 を自分で一覧し、鮮度とバイト数を確かめる |
| 毎日 09:20 | `spool-cleanup.sh` | R2 が確認した手元のアーカイブを 1 つずつ削除 |
| 日曜 09:30 | `prune.sh` | 手元のスプールを経過日数で削除 |
| 日曜 09:35 | `prune-r2.sh` | R2 を経過日数で削除 |
| 日曜 09:40 | `reconcile-r2.sh` | 名簿のどの行でも説明できない R2 のオブジェクトを報告 |
| 30 分ごと | `health-check.sh` | すべての出力の鮮度を確かめ、通知する |

`cron-wrap.sh` は `health-check.sh` 以外のすべてのジョブを包みます
（[アラート](#アラート)）。2 つの削除が守る期間は
[データの保存期間](#データの保存期間)にあります。

### インストールと更新

初めてインストールする前に、healthchecks.io で次のチェックを作ります：

- `agencies.tsv` の行ごとに 1 つ、その `ping_url` 用。周期 10 分、猶予 5 分。
- `ALERT_PING_URL` 用の「collector health」チェックを 1 つ。周期 1 時間、猶予 30 分。

ファイルはワークステーションのリポジトリのルートから写します。日次のジョブが `bin/` から
動いていない時間、つまり 09:00〜09:45 JST 以外に行います：

```bash
KEY=~/.ssh/<key>; VM=opc@<oci-public-ip>
ssh -i $KEY $VM 'mkdir -p /home/opc/collector/{etc,bin,data}'
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/rt-poller@.service oracle_cloud/v3/logrotate-collector.conf oracle_cloud/v3/crontab.snippet $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'
```

事業者の名簿は、初めてのインストールのときだけ写します。更新のときに写すと、動いている名簿と
その ping の URL が例の内容で置き換わります：

```bash
scp -i $KEY oracle_cloud/v3/etc/agencies.tsv.example $VM:/home/opc/collector/etc/agencies.tsv
# replace the FILL-ME ping URLs in etc/agencies.tsv, then expect no BAD ROW and a count of 0:
ssh -i $KEY $VM "awk -F'\t' '/^#/{next} NF!=6 {print \"BAD ROW: \" \$0}' /home/opc/collector/etc/agencies.tsv"
ssh -i $KEY $VM 'grep -c FILL-ME /home/opc/collector/etc/agencies.tsv'
```

VM 上で、ユニットとログのローテーションをインストールします：

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo cp /home/opc/logrotate-collector.conf /etc/logrotate.d/collector
sudo systemctl daemon-reload
```

cron は `~/.bashrc` を読まないので、設定は `/etc/environment` に書きます：

- `OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ACCESS_KEY_ID`、
  `OBJECT_STORE_SECRET_ACCESS_KEY`
- `spool-cleanup.sh` が必須とする `SPOOL_DISK_BUDGET_BYTES`
- `ALERT_PING_URL`。任意で `CRON_ALERT_PING_URL` も（[アラート](#アラート)）
- ポーラーがアプリに送るなら、2 つの `COLLECTOR_INGEST_*` の値
  （[アプリへの送信](#アプリへの送信)）

ユニットは `EnvironmentFile=` でこのファイルを読みます。R2 に接続する crontab の行は、自分で
このファイルを読み込みます。`health-check.sh` を含むほかのジョブは、cron の PAM 設定
（`pam_env`）を通してだけ値を受け取ります。これらの値を使うジョブを足すときは、同じように
ファイルを読み込ませます。

スニペットのジョブは crontab をインストールした時点ですべて動き出すので、先に値を設定します。
インストールは crontab 全体を置き換えます：

```bash
crontab -l > /tmp/crontab.backup.$(date +%s)
crontab /home/opc/crontab.snippet
```

行ごとにポーラーを 1 つ起動します：

```bash
sudo systemctl enable --now rt-poller@1 rt-poller@8 rt-poller@9 rt-poller@10
journalctl -u rt-poller@8 -n 5
```

新しい `bin/` を写したら、次の再起動を待たずに今すぐ使うよう、ポーラーを再起動します：
`sudo systemctl restart 'rt-poller@*'`。VP のポーラーが動いているところでは
`'vp-poller@*'` も再起動します。翌朝、cron が動いたことを確かめます：

```bash
tail -20 /home/opc/collector/cron.log
systemctl status 'rt-poller@*' --no-pager
```

ワークステーションでは `.env` で `COLLECTOR_DATA_DIR=/home/opc/collector/data` を設定し、
`make fetch` が VM にまだある RT と静的のアーカイブを写します。`spool-cleanup.sh` は R2 が
確認したアーカイブを消すので、VM とワークステーションでは件数が違います。それらを比べても
一致の確認にはなりません。

### 青森の静的データ

事業者 1（青森）には、静的 zip を直接指す URL がありません。元はオープンデータの索引ページで、
`aomori_index_scrape` 戦略がそれを読みます。そのため `agencies.tsv` の `static_url` は空で、
VM はそれを取得しません。青森の新しい時刻表は、
`poetry run python gtfs_pipeline.py refresh-static --agency-id 1` か、同じコードを動かす
管理画面の Agencies ページでの時刻表の再読み込みからしか入りません。`make fetch-ingest` では
更新されません。VM から写した zip を読み込むだけで、VM に青森の新しい zip が届くことは
ないからです。広島の事業者（8、9、10）の静的 zip は VM で取得します。

同じ理由で、R2 の `static/1/` には VM がかつて持っていたものしかなく、VM 上の
`data/1/static/` と同じだけ古いままです。

### 日次の R2 同期、検証、片付け、削除

`sync-r2.sh` は VM の `data/<id>/{rt,vp,static}` を R2 に写します。成功すると
`.sync-r2.last-ok` を書きます。この印が、すべての削除の前に一致を確かめる関門です：

- `prune.sh`、`prune-r2.sh`、`reconcile-r2.sh --execute` は、印が新しくなければ実行を拒否します
  （終了コード 65）。
- どれだけ新しければよいかは `SYNC_R2_MAX_STALE_DAYS`（既定 3）で決まります。

日曜の削除を当てにする前に、印が今朝のものかを確かめます：

```bash
ls -l /home/opc/collector/.sync-r2.last-ok
```

`verify-r2.sh` は `sync-r2.sh` の終了状態を信じません。まだ動いている同期がロックを放すのを
待ち、各事業者の R2 のオブジェクトを自分で一覧して、手元のディスクと比べて鮮度とバイト数を
確かめます。`VERIFY_R2_SYNC_WAIT_SECONDS`（既定 1 時間）を超えて待てば、それを問題として
報告します。

`spool-cleanup.sh` は、`prune.sh` の期間よりずっと前に、ファイルごとに手元のディスクを
空けます。RT、VP、静的のアーカイブは、自分で取った R2 の一覧でバイト数が一致した時点で
消します。アップロードに失敗したものや一部だけ届いたものは残り、`sync-r2.sh` が再試行します。
残ったバイト数が必須の `SPOOL_DISK_BUDGET_BYTES` を超えれば、ジョブは失敗します。予算に収める
ためにさらに消すことはしません。

`spool-cleanup.sh` も `prune.sh` も、同期の最中には削除しません。`sync-r2.sh` は各アーカイブを
リンク越しに読むので、途中でファイルが消えるとその事業者の同期が失敗し、印が書かれません。
どちらのジョブも同期のロックを待ち、終わるまで持ち続けるので、その間に始まった同期は翌日まで
とばされます。`SPOOL_CLEANUP_SYNC_WAIT_SECONDS` や `PRUNE_SYNC_WAIT_SECONDS`（どちらも既定
1 時間）を超えて待てば、何も消さずにジョブを失敗させます。終了コードはそれぞれ 1 と 65 です。

`prune-r2.sh` は[データの保存期間](#データの保存期間)にある R2 の期間を守ります。見るのは今の
名簿にある ID の下だけです。残りは `reconcile-r2.sh` が見ます。バケット全体を一覧し、もう
`agencies.tsv` にない ID の下のオブジェクトや、名前が命名規則
（`rt/<id>/<YYYYMMDD>.tar.gz`、`vp/<id>/<YYYYMMDD>.tar.gz`、
`static/<id>/gtfs_static_<YYYYMMDD>.zip`）に合わないオブジェクトに印を付けます。既定では
報告するだけで、`cron-wrap.sh` が通知するよう 0 以外で終了します。削除するには、`--execute`
か `RECONCILE_R2_EXECUTE=1` を付けて手で実行し直します。そのときは、削除する直前に各
オブジェクトを確かめ直します。

### アプリへの送信

各ポーラーは、取得に成功した protobuf を `COLLECTOR_INGEST_INTERVAL_SEC`（既定 300）ごとに、
動いている API に送れます。ポーリングの間隔と同じにすれば毎回送ります。両側に同じシークレットを
設定します。コレクター側には、`/updates` を付けない API のコレクター用の基底パスを設定します：

```bash
# API environment
COLLECTOR_INGEST_SECRET=<generate-a-long-random-secret>

# Oracle /etc/environment
COLLECTOR_INGEST_URL=https://<api-host>/internal/collector
COLLECTOR_INGEST_SECRET=<same-secret>
```

ユニットは起動するときに `/etc/environment` を読むので、ポーラーを再起動します：

```bash
sudo systemctl restart 'rt-poller@*'
```

2xx の応答は、そのポーリングが `updates` ではなく `updates_live` に届いたことを示します。日が
履歴に入るのは、日次の昇格（`POST /internal/cron/ingest`）が締まった JST の日を `updates_live`
から `updates` と `agg_*` へ写したときです。送信に失敗すると記録され、ポーリングは続きます。
次の送信がより新しいスナップショットを送ります。エンドポイントは認証され、再試行された送信は
コレクターの元のファイル名で取り除きます。

### アラート

事業者ごとのチェックが見るのは RT のポーリングだけで、しかも ping できるほど動いている
ポーラーだけです。残りは `health-check.sh` と `cron-wrap.sh` が見ます。静的の取得、R2 への
写し、空の出力、設定されたのに一度も起動していない事業者です。どちらも「collector health」
チェックに報告します：

```bash
# on the VM, /etc/environment:
ALERT_PING_URL=https://hc-ping.com/<collector-health-uuid>
```

- `cron-wrap.sh` は、包んだジョブが失敗すると、終了状態と出力の末尾を付けて `<url>/fail` に
  ping します。
- `CRON_ALERT_PING_URL` を設定すると、`cron-wrap.sh` は代わりにそちらへ報告するので、ジョブの
  失敗に専用のチェックを持たせられます。このチェックには正常を知らせる ping がどこからも
  届きません。ping がないことを失敗と見なさないよう周期を十分長く取り、失敗したジョブを
  直したら URL そのものに手で ping します。
- `health-check.sh` は包まれずに 30 分ごとに動きます。すべてが新しければ URL そのものに、
  そうでなければ理由を付けて `<url>/fail` に ping します。
- `ALERT_PING_URL` が未設定なら、コレクターは記録するだけです。何も失敗せず、何も通知しません。

しきい値は `/etc/environment` で上書きでき、既定値は `health-check.sh` にあります。
`SYNC_R2_MAX_STALE_DAYS` は `prune.sh` と共有なので、削除を止める R2 の古さが、そのまま
アラートを出す古さです。当てにする前に確かめます：

```bash
/home/opc/collector/bin/health-check.sh; echo "exit=$?"     # expect exit=0
ALERT_PING_URL= COLLECTOR_BASE=/tmp/nope /home/opc/collector/bin/health-check.sh; echo "exit=$?"
# expect exit=64 (missing roster) and the reason on stderr, nothing pinged
```

### VehiclePositions のアーカイブ

アプリの遅延の数値はすべてフィードの TripUpdates の予測（`dep_delay`）で、観測した発車では
ありません。予測がバスの実際の動きからどれだけ外れるかを測るため、コレクターは GTFS-RT の
VehiclePositions をアーカイブし、そこから停留所の通過を組み立て直します
（`scripts/validate_vp_predictions.py`、
[予測の検証](features/prediction-validation.ja.md)）。観測した通過に基づく値の基準を作れば、
どのフィードの予測でも順位を付けない事業者のボードで、その基準で順位を付けられます。そのため
収集は続けます。その基準を断念したときにだけ[止める](#止める)の手順を実行します。

アプリはこれらのサンプルを取り込みません。`make fetch` は `rt/` と `static/` だけを写し、
`ml/sync.py` と `scripts/catch_up_from_r2.py` もその 2 つの接頭辞しか一覧しません。

ポーリングの結果が置かれる場所：

- VM 上では、`vp-poller.sh`（`vp-poller@<id>`）がポーリングごとに生の FeedMessage を 1 つ
  `data/<id>/vp/<UTCDAY>/VehiclePosition_HHMMSS.pb` に書きます。アプリには送りません。
- `rotate-day.sh` は、`rt/` と同じように、締まった UTC の日を
  `data/<id>/vp/<YYYYMMDD>.tar.gz` にまとめます。
- R2 では、`rt/<id>/` の隣の `vp/<id>/<YYYYMMDD>.tar.gz` に置かれます。

各ジョブの扱い：

- `rotate-day.sh`、`sync-r2.sh`、`spool-cleanup.sh`、`prune.sh` は、`rt/` と同じく、ディスク上に
  あるすべての `data/*/vp` ディレクトリを扱います。そのため収集を止めた後も、最後の日は R2 に
  届きます。`vp/` のアップロードに失敗すると、`rt/` の失敗と同じく `sync-r2.sh` が失敗します。
  印は書かれず、後の実行が成功するまで `prune.sh` は止まります。
- `health-check.sh` と `verify-r2.sh` は、`etc/vehicle_positions.tsv` に挙げたフィードだけを
  確かめます。求めるのは、間隔 × `VP_STALE_FACTOR` より新しいサンプルと、RT のしきい値で見て
  新しく、バイト数も一致する `vp/<id>/` の日です。`VP_STALE_FACTOR` の既定は 60 です。20 秒
  間隔なら 20 分で、`RT_STALE_FACTOR` が 60 秒の RT フィードに与える猶予と同じです。
- `reconcile-r2.sh` と `prune-r2.sh` は、`agencies.tsv` にある ID なら `vp/<id>/` を想定どおりの
  ものとして扱います。収集を止めても、アーカイブが孤立したものになることはありません。
  `prune-r2.sh` は `R2_VP_RETENTION_DAYS` でそれを削除します。

#### 有効にする

`etc/vehicle_positions.tsv` はフィードを並べます（`id, name, interval, url`、タブ区切り）。
どの ID も `agencies.tsv` の行でなければなりません。行のない事業者では VP のポーラーは動かず、
ファイルそのものがなければ、上のことは何も変わりません。ファイルは 09:00〜09:45 JST 以外の
時間に写し、それからユニットをインストールします：

```bash
# from the workstation's repo root (KEY and VM as in Install or update):
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/etc/vehicle_positions.tsv.example $VM:/home/opc/collector/etc/vehicle_positions.tsv
scp -i $KEY oracle_cloud/v3/vp-poller@.service $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'

# on the VM: the TABs survived, and each url answers 200 with a nonzero body.
# Delete any row that does not before enabling its unit.
awk -F'\t' '!/^#/ && NF!=4 {print "BAD ROW: " $0}' /home/opc/collector/etc/vehicle_positions.tsv
for u in $(awk -F'\t' '!/^#/ && NF==4 {print $4}' /home/opc/collector/etc/vehicle_positions.tsv); do
    curl -s -o /dev/null -w "%{http_code} %{size_download} $u\n" "$u"
done

sudo cp /home/opc/vp-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vp-poller@8 vp-poller@9 vp-poller@10
journalctl -u vp-poller@8 -n 5    # expect "OK VehiclePosition_HHMMSS.pb" lines
```

ユニットは、その行を足したのと同じ作業のうちに有効にします。`health-check.sh` は、`vp/`
ディレクトリのないフィードが一覧にあると通知するからです。09:00〜09:15 JST は避けます。
09:15 の `verify-r2.sh` が見つけるべき締まった VP の日が、まだないからです。翌朝、`cron.log` に
`rotated .../vp/<day>.tar.gz` と `[a8] vp synced` が出ているはずです。

#### 止める

収集を止めるには、止めたフィードについて `health-check.sh` が通知する前に、ポーラーを止め、
その行か `etc/vehicle_positions.tsv` 全体を、一度に削除します：

```bash
sudo systemctl disable --now vp-poller@8 vp-poller@9 vp-poller@10
rm /home/opc/collector/etc/vehicle_positions.tsv
```

翌朝の cron が最後の途中の日を tar にまとめ、`vp/<id>/` にアップロードし、R2 が確認したら
手元の写しを片付けます。`data/<id>/vp/` が空になったら、それらのディレクトリを削除します。
残すと `sync-r2.sh` が毎日それらを同期し続け、そこでの一時的な失敗でも成功の印が書かれなく
なります。`rmdir` は、まだ確認されていない日が残るディレクトリの削除を拒否します：

```bash
rmdir /home/opc/collector/data/8/vp /home/opc/collector/data/9/vp /home/opc/collector/data/10/vp
```

アーカイブは R2 に残ります：

```bash
aws s3 ls "s3://$OBJECT_STORE_BUCKET/vp/" --recursive --endpoint-url "$OBJECT_STORE_ENDPOINT"
```

## データの保存期間

各ストアがデータをどれだけ保つかは、この表だけに書きます。下のすべての削除スクリプトと設定が
この表を参照します。期間を変えるときは、ここと、それを守るものを一緒に変えます。

| ストア | 保存期間 | 守るもの | 設定 |
|---|---|---|---|
| R2 `rt/<id>/`（生の GTFS-RT のアーカイブ） | 1,825 日 | `oracle_cloud/v3/bin/prune-r2.sh` | `R2_RT_RETENTION_DAYS` |
| R2 `static/<id>/`（GTFS 静的の zip） | 3,650 日。各事業者の現在の時刻表は常に残す | `prune-r2.sh` | `R2_STATIC_RETENTION_DAYS` |
| R2 `vp/<id>/`（VehiclePositions のアーカイブ） | 180 日 | `prune-r2.sh` | `R2_VP_RETENTION_DAYS` |
| Oracle 上のコレクターのスプール（上のものの手元の写し） | RT と VP は 90 日、静的は 365 日。ほとんどのファイルは、R2 が写しを確認した時点でそれより早く消える | `oracle_cloud/v3/bin/prune.sh`、`spool-cleanup.sh` | `RETENTION_DAYS`、`STATIC_RETENTION_DAYS` |
| ClickHouse `updates`、本番 | 削除がオフ（既定）の間はすべての日。オンなら 400 日で、UTC の月単位で削除し、すべての日付が集計済みでない月は決して削除しない（下記） | `gtfs_pipeline.py prune-updates`（`pipeline/retention.py`） | `--days`（既定 400、定数 `UPDATES_RETENTION_DAYS`）。スイッチ `updates_prune_enabled` |
| ClickHouse `updates_live` | 3 日 | テーブルの TTL（`db/clickhouse/schema.sql`） | なし |
| ClickHouse `updates_filed`（付け替えた行） | `updates` に従う：まだ持っている日付 | `pipeline/refiled.py`：`updates` の行を書き換える処理はすべて、先に影響する日付を帳消しにし（`rows_rewritten`）、その行は事業者の次の analyze で消える | なし |
| ClickHouse `updates_filed_dates` | 無期限。日付の書き込みまたは帳消しごとに小さな行が 1 つ | なし | なし |
| ClickHouse `updates`、VPS の ML レプリカ | 同期したすべての日。ディスクに空きが要るまで | 手で間引く（`docs/features/ml-forecast.md`、「Trimming it」） | なし |
| Postgres `agg_*`（下の 1 つを除く） | 無期限。analyze は事業者の保存の下限（下記）より前の日付を作り直さない | 削除するものはない | なし |
| Postgres `agg_route_forecast_ml`（公開した ML の予測） | 各運行日から 14 日 | `pipeline/ml_forecast_ingest.py`、予測を取り込むたび（定数 `FORECAST_ML_RETENTION_DAYS`） | なし |
| ClickHouse の集計（`pipeline.ch_aggregates.COPIED_TABLES` と `INTERNAL_TABLES`） | 無期限、`agg_*` と同じ | 削除するものはない | なし |

プライバシーポリシーが定める個人データとログの保存期間は `pipeline/retention.py` にあり、API が
毎日それを守ります。

### この期間にする理由

- **R2 の生の RT と静的データ**は何年も保ちます。R2 は、ほかのすべてを作り直す元だからです。
  追いつき処理は本番の `updates` をここから作り直し、ML レプリカはここから再生し、オープン
  データセットもここから作ります。静的 zip がそれを使うリアルタイムの日より長く残るのは、
  再生がそれらの日より前に各時刻表の版を読み込む必要があるからです。
- **R2 の VehiclePositions** は、フィードの予測遅延を観測した通過と照らし合わせるために集めます
  （[予測の検証](features/prediction-validation.ja.md)）。180 日あれば検証 1 回とその再実行を
  まかなえます。サンプルは車両の記述子を含むので、それより長くは残しません。観測した通過に
  基づく値の基準もそこまでしか遡れないので、それを作るときはこの期間を見直します。
- **本番の `updates`** は、削除をオンにすると 400 日を保ちます。レポートの最も広い期間である
  1 年に余裕を加えたものです。古い日は R2 から再生でき、その集計は無期限に残ります。
- **`agg_*` と ClickHouse の集計**は小さく、すべてのページが読むので、すべての履歴を保ちます。
  analyze は ClickHouse の集計を `agg_*` と同じ範囲から作り、Postgres に写します。
- Postgres の **ML の予測**は、これから先の日について、予測のセルを埋めます。とうに過ぎた日の予測は
  そこで役に立たないので、2 週間だけ保ちます。
- **VPS のレプリカ**は使い捨てで R2 から作り直すので、ディスクが期間を決めます。再生で戻せるのは
  R2 がまだ持っているものだけです。

### 保存の下限と `updates` の削除

各事業者は**保存の下限**を持つことがあり、それは常にある月の 1 日です。下限がどこにあり、
その前の日付がなぜ確定しているかは `pipeline.retention.retention_floor` に書いてあります。
運用者にとっての意味は次のとおりです：

- 増分でも全体でも、どの analyze も、下限より前の日付の集計を消したり作り直したりしません。
  Postgres でも、ClickHouse の集計でも、フィード品質のスコアカードでも同じです。
- 手法や作成処理を変えても、作り直すのは下限以降の日付だけです。古い集計は作られたときの
  手法のままで、削除のたびにその手法が記録されます（`updates_pruned_months.method_version`）。
  期間が下限より前に及ぶレポートやエクスポートは、その手法を刻印に示します。
- 後から補完や時刻の付け直しで下限より前に入った行は、決して集計されません。
- 下限より前の ClickHouse と Postgres の食い違いは、決して直されません。ClickHouse に移した
  テーブルは、下限より前の履歴を Postgres にだけ持ちます。
- `scripts/ch_agg_parity.py` は、下限のある事業者では履歴全体の一致の確認を飛ばします。
  その台帳が、もう日付ごとには `updates` と一致しないからです。

下限は `updates_pruned_months` から決まり、この表に書くのは実際の削除だけです。何も削除して
いない事業者には下限がなく、analyze はどの日付も作り直せます。削除のスイッチをオフにすると
以後の削除は止まりますが、下限はすべて残るので、すでに削除した月の集計もそのまま残ります。

`prune-updates` が `updates` の UTC の 1 か月を削除するのは、その月全体が期間を過ぎていて、
その月に行を持つすべての事業者が、`pipeline.retention.plan_updates_prune` が定める保留を
すべて解いている場合だけです。削除すると、それらの事業者では下限が翌々月の 1 日に上がります。
1 月を削除すると下限は 3 月 1 日になり、`updates` がまだ 2 月の行を持っているうちに、2 月の
集計が確定します。ドライランは、各月を何が保留しているかを表示します。

1 つの保留は月全体にかかり、どの事業者にも属しません。新しい下限の前日に入る読み取りが、
まだ届きうる場合です。その日の読み取りは、下限にあたる日の 08:00 JST まで届き続け、そのような月に
届くのは短い `--days` の期間だけです。この保留は時間がたてば解け、analyze しても解けません。

ほかの保留は、それぞれ月を保留している事業者を示します：

- 論理削除されているか、`agencies` の行がないため、`analyze_all` が決して訪れない事業者
- その月にある、集計のない運行日
- 新しい下限の日までの日付で、台帳がもう `updates` と一致しないもの
- Postgres の写しと食い違う ClickHouse の集計
- analyze がまだ適用していない時刻表や作成処理の変更、または作成後に有効な時刻表の版が
  変わった日付

どれも、その事業者を analyze すれば解けます。例外は 2 つで、その事業者の行を残すか削除するかを
運用者が決めます。`analyze_all` が決して訪れない事業者と、下限より前にあり analyze が決して
作らない、集計のない日付です。

いずれかの事業者に下限ができると、マイグレーションの実行は、作り直せる集計もほかのテーブルと
同じに扱います（`db.migrate.data_losing_tables`）。下限より前のそれらの行は、どの analyze も
戻さないからです。そのあと `migrate up` は、データを失う未適用のマイグレーションを拒否し、何も
適用しません。`migrate up` はすべてのデプロイで動きます。拒否するのは、そうした行や列の削除、
truncate、drop、analyze が埋める列の追加、そうしたテーブルの作成です。所有者が、それを実行する
デプロイで `--allow-destructive-up VERSION` か、環境変数 `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2` に
各バージョンを指定します。`migrate down` は、印の有無にかかわらず、そうした down
マイグレーションを `--force-destructive` なしには拒否します。

ライブのレポートは、読み取りの途中で削除が持ち去った行を欠いた答えを、決して返したり
キャッシュしたりしません。各ライブの読み取りは、スキャンを始める前と最後のスキャンを終えた後に、
下限を確かめます（`pipeline.retained_reads`）。削除はいつも下限を記録した後に来るので、古い下限が
見えている読み取りは、行が消える前に読み終えています。開始より後に下限が動いていれば答えません：

- キャッシュするレポート、Ask のツール、地図の日付なしの系統表示の日付チェックは、答えを保存したり
  返したりする前に確かめます。拒否されたら 1 回だけ計算し直すので、自分で決めた期間は新しい下限
  から始まります。求められた期間が下限より前から始まるなら拒否します。
- スナップショットは、保存する前に確かめます。
- その他の API リクエストは、応答を送る前に確かめ、下限より前の読み取りと同じように拒否します。

月を削除する実行は、新しい下限を記録してから、最初の削除の前に
`pipeline.retention.LIVE_REQUEST_DRAIN_SECONDS` だけ待ちます。すでに動いている読み取りは、
ほぼ必ずその間に終わります。待つあいだ、影響する事業者の取り込みのロックを持ちます。それに
出会った analyze や昇格は、列に並ぶのではなく断られます。スタンドアロンのポーラーは日次の
ステップを後で再試行し、cron ポークは `skipped` と記録され、CLI は終了します。`prune-updates`
も同じく、日次のステップがロックを持っていれば終了します。そのため、日次のステップを避けて
予定します。スタンドアロンのポーラーなら 00:00 と 09:00 JST の少し後、Railway なら 00:05 JST の
ポークです。何も削除しない実行は待ちません。

`migrate up` は、何かを適用する前に下限があるかどうかを 1 回だけ読みます。そのため、初めて
下限を記録する削除は、デプロイと重ねてはいけません。

途中で失敗した実行は、それまでに削除した行数を記録した `retention` の行を `pipeline_runs` に
残します。届かなかった月は、`dropped_at` が空のまま `updates_pruned_months` に残ります。その
下限は有効で、次の実行が新しい行のもとでそれらを削除します。つまり `dropped_at` が空なのは、
その行を書いた実行が削除を確かめなかったことしか示しません。`updates` がまだその月を
持っているかは、ClickHouse の `system.parts` でわかります。

本番は `standalone` の Compose プロファイルで動きます（`docs/deploy-standalone.md`）。削除を
オンにする手順は次のとおりです：

1. 最新のビルドで動かします（`docs/deploy-standalone.md` の 7 節）。
2. ホストの crontab に `prune-updates` を、ポーラーの日次ステップと夜間のバックアップを
   避けた時刻で加えます。cron はホストのタイムゾーンで動きます。たとえば JST に設定した
   ホストでは：

   ```cron
   30 5 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py prune-updates >>"$HOME/transit-prune.log" 2>&1
   ```

   この行を加えるまで crontab には何も入っていないので、スイッチだけで削除が動き出すことは
   ありません。
3. `docker compose --profile standalone exec app python gtfs_pipeline.py prune-updates --dry-run`
   を実行します。スイッチがどうであれ、何も書きません。期間を過ぎた月を 1 つずつ表示します。
   削除する月はそれぞれが設定する下限とともに、残す月はそれを残させる事業者と日付とともに
   出ます。名前の出た事業者は、先に analyze します。
4. `/admin/flags` から `updates_prune_enabled` をオンにするか、`.env` に
   `UPDATES_PRUNE_ENABLED=true` を設定して
   `docker compose --profile standalone up -d app` を実行します。
5. 最初の実行の後、ボードでその `retention` の行を確かめ、`updates_pruned_months` にある
   その実行の行で `dropped_at` が設定されていることを確かめます。

Railway では、アーカイブの取り込みのジョブで、`analyze_all` の後に
`python gtfs_pipeline.py prune-updates` を加えます（`docs/deploy-railway.ja.md` の
「コレクターがフィードを R2 にアーカイブするなら」）。その前に、そのジョブが
`ALTER TABLE updates DELETE` を実行しないことを確かめます。delete は下限を設定しないので、
次の analyze が、消した行の集計を消してしまいます。ドライラン、スイッチ、確認は上と同じです。

削除した月の行は、R2 からの再生でしか戻りません。その集計には再生は要りません。
