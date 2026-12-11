# コレクター、監視ハブ、データの保存期間の運用

[English](ops-monitoring-deploy.md) | 日本語

この文書は 3 つのことを扱います。Oracle のコレクターは、すべてのフィードをポーリングし、
Cloudflare R2 にアーカイブします。VPS の監視ハブは、コレクター、R2、GitHub を見張ります。
保存期間の表は、各ストアがデータをどれだけ保つかを示します。各スクリプトとユニットファイルに
固有の詳細は、それぞれの先頭のコメントにあります。この文書はそれらの順序と、複数のファイルに
またがる事実を持ちます。

## Oracle のコレクター

コレクターは Oracle Cloud の VM 上の `/home/opc/collector` で、`oracle_cloud/v3/` のファイル
から動きます。そのスクリプトは `oracle_cloud/v3/tests/` がテストします。各事業者の GTFS-RT
TripUpdates をポーリングし、静的 GTFS の zip を取得し、両方を日ごとに保存して R2 に写します。
ほかのすべては、この R2 から作り直されます。

### 動いているもの

`etc/agencies.tsv` は事業者を 1 行に 1 つ、タブ区切りで挙げます：
`id, name, interval_sec, feed_url, static_url, ping_url`。

- `rt-poller@<id>`（systemd、`rt-poller@.service`）は、1 行の `feed_url` を `interval_sec`
  ごとにポーリングし、`data/<id>/rt/<UTCDAY>/TripUpdate_HHMMSS.pb` に書きます。取得に成功すると、
  その行の `ping_url` に ping します。ping は多くても 5 分に 1 回です。
- `vp-poller@<id>` は、`etc/vehicle_positions.tsv` のフィードの VehiclePositions をアーカイブ
  します（[VehiclePositions のアーカイブ](#vehiclepositions-のアーカイブ)）。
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
| :05 と :35 | `status-snapshot.sh` | 運用状態の文書を書く |
| :07 と :37 | `publish-status.sh` | それを GitHub に送る |
| :10 と :40 | `storage-metrics.sh` | ストレージの文書を書く |
| :12 と :42 | `publish-status.sh` | そちらも GitHub に送る |

`cron-wrap.sh` は `health-check.sh` 以外のすべてのジョブを包みます
（[アラート](#アラート)）。2 つの削除が守る保存期間は
[データの保存期間](#データの保存期間)にあります。

### インストールと更新

初めてインストールする前に、healthchecks.io で、`agencies.tsv` の各行の `ping_url` のための
チェック（周期 10 分、猶予 5 分）を 1 つずつと、`ALERT_PING_URL` のための「collector health」
チェック（周期 1 時間、猶予 30 分）を 1 つ作ります。

ファイルはワークステーションのリポジトリのルートから写します。日次のジョブが `bin/` から動いて
いない時間、つまり 09:00〜09:45 JST 以外に行います：

```bash
KEY=~/.ssh/<key>; VM=opc@<oci-public-ip>
ssh -i $KEY $VM 'mkdir -p /home/opc/collector/{etc,bin,data}'
scp -i $KEY oracle_cloud/v3/bin/* $VM:/home/opc/collector/bin/
scp -i $KEY oracle_cloud/v3/rt-poller@.service oracle_cloud/v3/logrotate-collector.conf oracle_cloud/v3/crontab.snippet $VM:/home/opc/
ssh -i $KEY $VM 'chmod +x /home/opc/collector/bin/*.sh'
```

初めてのインストールのときだけ、事業者の一覧も写します。更新のときに写すと、動いている一覧と
その ping の URL が例の内容で置き換わってしまいます：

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

設定は `/etc/environment` に書きます（cron は `~/.bashrc` を読み込みません）。
`OBJECT_STORE_ENDPOINT`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ACCESS_KEY_ID`、
`OBJECT_STORE_SECRET_ACCESS_KEY`、`SPOOL_DISK_BUDGET_BYTES`、続いて `ALERT_PING_URL`
（任意で `CRON_ALERT_PING_URL` も）、`ORACLE_STATUS_GH_TOKEN`、下で説明する 2 つの
`COLLECTOR_INGEST_*` の値です。ユニットは `EnvironmentFile=` でこのファイルを読みます。
R2 や GitHub に接続する crontab の行は自分でこのファイルを読み込み、`health-check.sh` を
含むほかのジョブは cron の PAM 設定（`pam_env`）を通してだけ値を受け取ります。
そのため、これらの値を使うジョブを crontab に足すときは、同じように読み込ませます。
スニペットのジョブはインストールした時点ですべて動き出すので、インストールする前に
これらを設定します。インストールは crontab 全体を置き換えます：

```bash
crontab -l > /tmp/crontab.backup.$(date +%s)
crontab /home/opc/crontab.snippet
```

行ごとにポーラーを 1 つ起動します：

```bash
sudo systemctl enable --now rt-poller@1 rt-poller@8 rt-poller@9 rt-poller@10
journalctl -u rt-poller@8 -n 5
```

新しい `bin/` を写したら、次の再起動を待たずに今すぐそれを使うよう、ポーラーを再起動します：
`sudo systemctl restart 'rt-poller@*'`。動いているところでは `'vp-poller@*'` も再起動します。
翌朝、cron が動いたことを確かめます：

```bash
tail -20 /home/opc/collector/cron.log
systemctl status 'rt-poller@*' --no-pager
```

ワークステーションでは `.env` が `COLLECTOR_DATA_DIR=/home/opc/collector/data` を設定し、
`make fetch` が VM にまだある RT と静的のアーカイブを写します。`spool-cleanup.sh` は R2 が
確認したアーカイブを削除するので、VM とワークステーションの件数は違い、それらを比べても一致の
確認にはなりません。

### 青森の静的データ

事業者 1（青森）には、静的 zip を直接指す URL がありません。元はオープンデータの索引ページで、
`aomori_index_scrape` 戦略がそれを読みます。そのため `agencies.tsv` の `static_url` は空で、
VM はそれを取得しません。青森の新しい時刻表は、
`poetry run python gtfs_pipeline.py refresh-static --agency-id 1` か、同じコードを動かす
管理画面の refresh-static の操作からしか来ません。`make fetch-ingest` はそれを更新しません。
VM から写した zip を読み込みますが、VM に青森の新しい zip が届くことはないからです。広島
（8、9、10）の静的 zip は VM で取得します。

同じ理由で、R2 の `static/1/` は VM がかつて持っていたものだけを持ち、VM 上の
`data/1/static/` と同じだけ古いままです。

### 日次の R2 同期、検証、片付け、削除

`sync-r2.sh` は VM の `data/<id>/{rt,vp,static}` を R2 に写し、成功すると `.sync-r2.last-ok`
を書きます。この印は、削除の前に一致を確かめる関門です。`prune.sh` は、これが新しくなければ
実行を拒否し（終了コード 65）、`prune-r2.sh` と `reconcile-r2.sh --execute` も同じです。
どれだけ新しければよいかは `SYNC_R2_MAX_STALE_DAYS`（既定 3）が決めます。日曜の削除を
当てにする前に、印が今朝のものかを確かめます：

```bash
ls -l /home/opc/collector/.sync-r2.last-ok
```

`verify-r2.sh` は、まだ動いている同期がロックを放すのを待ちます（`VERIFY_R2_SYNC_WAIT_SECONDS`、
既定 1 時間を超えれば、それ自体が問題です）。そのあと各事業者の R2 のオブジェクトを自分で
一覧し、`sync-r2.sh` の終了状態を信じるのではなく、手元のディスクと比べて鮮度とバイト数を
確かめます。

`spool-cleanup.sh` は、自分の R2 の一覧が RT、VP、静的のアーカイブのバイト数の一致を確認
したらすぐに、ファイルごとに手元のディスクを空けます。`prune.sh` の経過日数の期間よりずっと
前です。アップロードに失敗したアーカイブや一部だけアップロードされたアーカイブは残り、
`sync-r2.sh` が再試行します。片付けの後に残ったバイト数は、必須の `SPOOL_DISK_BUDGET_BYTES`
と比べます。それを超えれば失敗として報告し、さらに削除して応じることはしません。

`prune-r2.sh` は[データの保存期間](#データの保存期間)の R2 の保存期間を守ります。今の名簿に
ある ID の接頭辞しか見ないので、残りは `reconcile-r2.sh` が受け持ちます。これはバケット全体を
一覧し、もう `agencies.tsv` にない ID の下のオブジェクトや、名前が命名規則
（`rt/<id>/<YYYYMMDD>.tar.gz`、`vp/<id>/<YYYYMMDD>.tar.gz`、
`static/<id>/gtfs_static_<YYYYMMDD>.zip`）に合わないオブジェクトに印を付けます。既定では
報告するだけで、`cron-wrap.sh` が通知するよう 0 以外で終了します。削除するには、運用者が
`--execute`（または `RECONCILE_R2_EXECUTE=1`）を付けて手で実行し直します。そのときは、削除する
直前に各オブジェクトを確かめ直します。

### アプリへの送信

各ポーラーは、成功した protobuf を、動いている API に `COLLECTOR_INGEST_INTERVAL_SEC`
（既定 300。ポーリングの間隔と同じにすれば毎回送る）ごとに送れます。両側に同じシークレットを
設定し、Oracle 側の URL には、`/updates` を付けない API の基底パスを設定します：

```bash
# API environment
COLLECTOR_INGEST_SECRET=<generate-a-long-random-secret>

# Oracle /etc/environment
COLLECTOR_INGEST_URL=https://<api-host>/internal/collector
COLLECTOR_INGEST_SECRET=<same-secret>
```

続いてユニットを入れ直し、systemd を読み込み直し、ポーラーを再起動します：

```bash
sudo cp /home/opc/rt-poller@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart 'rt-poller@*'
```

2xx の応答は、ペイロードが `updates` ではなく `updates_live` に届いたことを意味します。履歴は
日次の昇格（`POST /internal/cron/ingest`）から来ます。昇格は締まった JST の日を `updates_live`
から `updates` と `agg_*` へ写します。送信に失敗すると記録され、ポーリングは続きます。次の送信が
より新しいスナップショットを送ります。エンドポイントは認証され、再試行はコレクターの元の
ファイル名で重複を取り除きます。

### アラート

事業者ごとのチェックが見るのは RT のポーリングだけで、しかも ping できるほど動いている
ポーラーだけです。残り（静的の取得、R2 への写し、空の出力、設定されたのに一度も起動していない
事業者）は `health-check.sh` と `cron-wrap.sh` が受け持ち、どちらも「collector health」
チェックに報告します：

```bash
# on the VM, /etc/environment:
ALERT_PING_URL=https://hc-ping.com/<collector-health-uuid>
```

`cron-wrap.sh` は、包んだジョブが失敗すると、ジョブの終了状態と出力の末尾を付けて
`<url>/fail` に ping します。`CRON_ALERT_PING_URL` が設定されていれば、`cron-wrap.sh` は
代わりにそちらへ報告するので、ジョブの失敗に専用のチェックを持たせられます。
このチェックには正常を知らせる ping がどこからも届かないので、ping がないことを
失敗と見なさないよう期間を十分長く取り、失敗したジョブを直したら URL そのものに
手で ping して戻します。
`health-check.sh` は包まれずに 30 分ごとに動き、すべてが新しければ
URL そのものに、そうでなければ理由を付けて `<url>/fail` に ping します。`ALERT_PING_URL` が
未設定なら、コレクターは記録するだけです。何も失敗せず、何も通知しません。

しきい値は `/etc/environment` で上書きでき、既定値は `health-check.sh` にあります。
`SYNC_R2_MAX_STALE_DAYS` は `prune.sh` と共有なので、削除を止める R2 の古さが、そのまま
アラートを出す古さです。当てにする前に確かめます：

```bash
/home/opc/collector/bin/health-check.sh; echo "exit=$?"     # expect exit=0
ALERT_PING_URL= COLLECTOR_BASE=/tmp/nope /home/opc/collector/bin/health-check.sh; echo "exit=$?"
# expect exit=64 (missing roster) and the reason on stderr, nothing pinged
```

### 状態とストレージのハートビート

`status-snapshot.sh` は、運用状態の文書（契約は `scripts/ops_status.py`）を 1 つ
`$COLLECTOR_BASE/.status/oracle-crawler-status.json` に書きます。`health-check.sh` と
`verify-r2.sh` がディスクに残すのと同じ証拠を読みます：RT と静的の鮮度、ディスク使用量、
`.sync-r2.last-ok`、`verify-r2.sh` の 2 つの印です。`.verify-r2.last-result`
（`<ISO8601> <ok|fail> <object_count>`）は、完了したすべての実行で書かれ、`failed` の状態を
決めます。`.verify-r2.last-success` は成功したときだけ書かれ、`last_success_at` は常にここから
来るので、失敗した実行の時刻が成功と見なされることはありません。成功の記録がなければ
`last_success_at` は `null` です。文書の中の不健全な状態は正当な結果であり、失敗ではないので、
このジョブがそれ自体で通知することはありません。

`storage-metrics.sh` は 2 つ目の文書（コンポーネント `"r2"`）を
`.status/r2-storage-status.json` に書きます。中身は VM のディスク使用量と、接頭辞（`rt/`、
`static/`、`vp/`）ごとの R2 のオブジェクト数とバイト数で、それぞれを警告と重大のしきい値と
比べます（`DISK_WARN_PCT`/`DISK_CRIT_PCT`、既定 80/90。
`R2_BYTES_WARN_THRESHOLD`/`R2_BYTES_CRIT_THRESHOLD`、既定 50/100 GiB）。`OBJECT_STORE_*` の
値が必要で、なければ `r2_state` は `not_applicable` です。一覧に失敗した接頭辞は、数値を null
にして `r2_state=failed` を報告し、`.storage-metrics.last-success` は、すべての接頭辞を一覧
できた最後の実行の時刻を保ちます。

`publish-status.sh` は、各文書を `repository_dispatch` イベントとして GitHub に送ります。
どれを送るかは `ORACLE_STATUS_FILE` と `ORACLE_STATUS_EVENT_TYPE` が選びます。認証には、この
リポジトリ用の fine-grained トークン `ORACLE_STATUS_GH_TOKEN` を使います。dispatch の
エンドポイントに与えられる権限は Contents の読み書きだけですが、これはコミットのプッシュも
できるので、プッシュの権限として保管し、ローテーションします。未設定なら、送信はオフであると
記録して 0 で終了し、ほかのジョブはすべてそのまま動きます。VPS はイベントを `gh` で読み戻す
ので（`.github/workflows/oracle-heartbeat-listener.yml` と `scripts/collect_oracle_status.py`、
`.github/workflows/r2-storage-heartbeat-listener.yml` と `scripts/collect_r2_status.py`）、
Oracle や R2 の認証情報が VPS に届くことはありません
（[最小権限の認証情報](#最小権限の認証情報)）。

### VehiclePositions のアーカイブ

アプリの遅延の数値はすべてフィードの TripUpdates の予測（`dep_delay`）で、観測した発車では
ありません。それらの予測がバスの実際の動きからどれだけ外れるかを測るため、コレクターは
GTFS-RT の VehiclePositions をアーカイブし、そこから観測した停留所の通過を組み立て直します
（`scripts/validate_vp_predictions.py`、
[予測の検証](features/prediction-validation.md)（英語））。このアーカイブは、観測した通過に
基づく値の基準の元にもなります。事業者のボードは、どのフィードの予測でも順位を付けないところで、
その基準で順位を付けられるので、収集は続けます。その基準を断念したときにだけ
[止める](#止める)の手順を実行します。アプリはこれらのサンプルを取り込みません。`make fetch` は
`rt/` と `static/` だけを写し、`ml/sync.py` と `scripts/catch_up_from_r2.py` もその 2 つの
接頭辞しか一覧しません。

サンプルが置かれる場所：

- VM 上では、`vp-poller.sh`（`vp-poller@<id>`）がポーリングごとに生の FeedMessage を 1 つ
  `data/<id>/vp/<UTCDAY>/VehiclePosition_HHMMSS.pb` に書きます。アプリには送りません。
- `rotate-day.sh` は、`rt/` と同じように、締まった UTC の日を
  `data/<id>/vp/<YYYYMMDD>.tar.gz` にまとめます。
- R2 では、`rt/<id>/` の隣の `vp/<id>/<YYYYMMDD>.tar.gz` に置かれます。

各ジョブがそれをどう扱うか：

- `rotate-day.sh`、`sync-r2.sh`、`spool-cleanup.sh`、`prune.sh` は、`rt/` と同じく、ディスク上の
  すべての `data/*/vp` ディレクトリに働くので、収集を止めた後も最後の日は R2 に届きます。`vp/`
  のアップロードに失敗すると、`rt/` の失敗と同じく `sync-r2.sh` が失敗し、`.sync-r2.last-ok`
  が書かれず、後の実行が成功するまで `prune.sh` は止まります。
- `health-check.sh` と `verify-r2.sh` は、`etc/vehicle_positions.tsv` に挙げたフィードだけを
  確かめます。確かめるのは、間隔 × `VP_STALE_FACTOR`（既定 60。20 秒の間隔なら 20 分で、
  `RT_STALE_FACTOR` が 60 秒の RT フィードに与える猶予と同じ）より新しいサンプルと、
  `vp/<id>/` にある、RT のしきい値で見て新しく、バイト数の一致する日です。
- `reconcile-r2.sh` と `prune-r2.sh` は、`agencies.tsv` にある ID の `vp/<id>/` を想定どおりの
  ものとして扱うので、収集を止めてもアーカイブが孤立したものになることはありません。
  `prune-r2.sh` は `R2_VP_RETENTION_DAYS` でそれを削除します。
- `storage-metrics.sh` は `vp_object_count`/`vp_bytes` を報告し、`r2_bytes_total` に含めます。
  `status-snapshot.sh` は VP を含めません。

#### 有効にする

`etc/vehicle_positions.tsv` はフィードを挙げます（`id, name, interval, url`、タブ区切り）。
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

ユニットは、その行と同じ作業のうちに有効にします。`health-check.sh` は、`vp/` ディレクトリの
ない一覧上のフィードについて通知するからです。09:00〜09:15 JST は避けます。その時間には、
09:15 の `verify-r2.sh` の実行が見つけるべき締まった VP の日がまだないからです。翌朝、
`cron.log` に `rotated .../vp/<day>.tar.gz` と `[a8] vp synced` が出ているはずです。

#### 止める

収集を止めるには、止めたフィードについて `health-check.sh` が通知する前に、すぐにポーラーを
止め、行（または `etc/vehicle_positions.tsv` 全体）を削除します：

```bash
sudo systemctl disable --now vp-poller@8 vp-poller@9 vp-poller@10
rm /home/opc/collector/etc/vehicle_positions.tsv
```

翌朝の cron の実行が最後の途中の日を tar にまとめ、`vp/<id>/` にアップロードし、R2 が確認
したら手元の写しを片付けます。`data/<id>/vp/` が空になったら、それらのディレクトリを削除
します。そうしないと `sync-r2.sh` が毎日それらを同期し続け、そこでの一時的な失敗が成功の印を
書かせなくします。`rmdir` は、まだ確認されていない日を持つディレクトリの削除を拒否します：

```bash
rmdir /home/opc/collector/data/8/vp /home/opc/collector/data/9/vp /home/opc/collector/data/10/vp
```

アーカイブは R2 に残ります：

```bash
aws s3 ls "s3://$OBJECT_STORE_BUCKET/vp/" --recursive --endpoint-url "$OBJECT_STORE_ENDPOINT"
```

## VPS の監視ハブ

監視ハブは、まとめた運用状態のページ、CLI、JSON のエンドポイント
（`scripts/ops_status_server.py`、`scripts/ops_status_page.py`）と、その上の、異常だけを
知らせるアラート（`scripts/ops_alerts.py`）です。どちらも `deploy/systemd/` の systemd の
ユニットとして配られます。

### 何が、どの権限で動くか

| ユニット | 種類 | きっかけ | 目的 |
|---|---|---|---|
| `ops-status.service` | `simple`（常駐） | `systemctl enable --now` | 認証付きの HTML/テキスト/JSON の状態ページを `127.0.0.1:8642` で配信する。 |
| `ops-alerts.service` + `ops-alerts.timer` | `oneshot` | タイマー、5 分ごと | 1 回のポーリング：今のまとめた状態の文書を保存した履歴と比べ、本当の遷移だけを報告する（`scripts/ops_alerts.py` 自身の docstring を参照）。 |

どちらも `User=root` で、`WorkingDirectory=/root/transit-app` のもとで動きます。このリポジトリ
が VPS 側で同じように動かしているほかのすべての自動化と同じです（`.claude/README.md` の
「VPS operations」の節を参照。永続的なクローン自体が `root` として用意され、所有されています）。
この 2 つのユニットを別の、より狭いシステムユーザーに分けるには、同じツリーを読み書きする、
root で動くほかの VPS のユニットすべてに影響させずに、チェックアウト自体の所有者を用意し直す
必要があり、ここでは扱いません。この機能の最小権限は、OS のユーザーではなく、*認証情報*を
絞ることで実現します（[最小権限の認証情報](#最小権限の認証情報)を参照）。

### 最小権限の認証情報

この機能のために本当に新しいシークレットは 1 つだけです。状態ページを守る HTTP Basic の
パスワード `OPS_STATUS_TOKEN` です（`deploy/systemd/ops-status.env.example` を参照）。これは
VPS だけのもので、このリポジトリのほかのどの認証情報とも関係がなく、もともと読み取り専用の
状態ページを読む以上の権限を与えません。`openssl rand -hex 32` で作り、決してコミットしないで
ください。

VPS 側では、ほかに新しい認証情報も、広げた認証情報も要りませんでした：

- **GitHub**（`scripts/collect_github_status.py`）：`gh` CLI を呼び出し、VPS にすでにある
  `gh auth` のセッションを使い回します。別のトークンはなく、新しいスコープも求めません。
- **Oracle**（`scripts/collect_oracle_status.py`）：GitHub Actions の実行ログを通して中継
  されたハートビートを読みます。VPS はどんな種類の Oracle の認証情報も持たず、とくに Oracle の
  SSH の秘密鍵は決して持ちません。VPS が侵害されても、Oracle に対して得るものはありません。
- **R2**（`scripts/collect_r2_status.py`）：Oracle と同じ中継の形です。ストレージの指標は
  Oracle（R2 の認証情報がもともとある場所）で集計され、集計した数値だけが GitHub を通して
  中継されます。VPS は R2/AWS の認証情報を持ちません。

任意の `OPS_ALERT_PING_URL`（[通知先](#通知先)）は、この機能が持ち込みうる、ほかに唯一の
シークレットに当たる値で、それも運用者が実際の通知の配信を設定すると決めた場合だけです。

### インストール

```bash
# 1. Status page token (required — the page fails closed without it):
sudo install -m 600 -o root -g root /dev/null /etc/transit/ops-status.env
echo "OPS_STATUS_TOKEN=$(openssl rand -hex 32)" | sudo tee /etc/transit/ops-status.env

# 2. Alerting overrides (optional — see ops-alerts.env.example):
sudo install -m 600 -o root -g root /dev/null /etc/transit/ops-alerts.env

# 3. Install the units:
sudo cp deploy/systemd/ops-status.service deploy/systemd/ops-alerts.service \
     deploy/systemd/ops-alerts.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ops-status.service ops-alerts.timer

# 4. Log rotation:
sudo cp deploy/logrotate/ops-monitoring /etc/logrotate.d/ops-monitoring
sudo logrotate -d /etc/logrotate.d/ops-monitoring   # dry run, confirm no errors
```

各ユニットファイルに固有の詳細（パス、正確な環境変数名）は、それぞれの先頭のコメントに
あります。この文書はそれらの順序だけを示します。

### 再起動の上限

`ops-status.service` は、もとからある `Restart=on-failure`/`RestartSec=5` に加えて
`StartLimitIntervalSec=300`/`StartLimitBurst=6` を設定します。5 分以内に 6 回落ちると、
systemd はそれ以上再試行しません。`systemctl status` は、たとえば誤った `EnvironmentFile` や、
すでにほかで使われているポートのために CPU を食い続ける、終わりのない再起動の繰り返しでは
なく、ただの `failed` を示します。

`ops-alerts.service` には、あえてそのような上限がありません。そのファイルのコメントを参照して
ください。これはタイマーが 5 分ごとに新しく呼び出す `Type=oneshot` のユニットで、本当の異常が
続くあいだは、終了コード 1 が*想定どおりの*正しい結果です。ここに起動の上限があると、障害の
最中にタイマーが新しいポーリングをまったく始められなくなり、障害のあいだ鳴り続けるべき唯一の
ものを黙らせてしまいます。それは、上限が防ぐはずの再起動の繰り返しより悪いことです。

### 通知先

`scripts/ops_alerts.py` は、`OPS_ALERT_PING_URL` を通して、毎回のポーリングの結果を外部の
エンドポイントに転送できます。Oracle のコレクター側で `oracle_cloud/v3/bin/alert-lib.sh` が
すでに使っている healthchecks.io 式の約束と同じです。設定した URL そのものへの ping は「今は
何も悪くない」を、`<url>/fail` への ping（POST の本文に、組み立てたアラートの文か、まだ悪い
ものの要約を載せる）は「何かが悪い」を意味します。どちらも今の健全さに従うので、障害中に
重複抑止の時間内に入ったポーリングも `/fail` を送ります。設定するには：

1. healthchecks.io 互換のサービスでチェックを作ります（または、変数を、素の POST の本文を
   受け付ける任意のエンドポイントに向けます）。
2. `/etc/transit/ops-alerts.env` に `OPS_ALERT_PING_URL=<that url>` を設定します（モード 600、
   **コミットしない**。URL そのものが持参人のシークレットで、それを持つ人は誰でも偽の
   「異常なし」を POST できます）。
3. `sudo systemctl restart ops-alerts.timer` で反映します。

変数を未設定のままにすることも完全に想定しています。配信は飛ばされ、既存の systemd の終了
コードによる合図（`systemctl --failed`、journald）はどちらの場合も変わりません。配信と何も
しない場合の正確な約束は `scripts/ops_alerts.py` のモジュールの docstring に、テストしている
振る舞いは `tests/unit/test_ops_alerts.py` の「ping delivery」の節にあります。

### スモークチェック

`scripts/ops_smoke_check.py` は、3 つの収集器（`github`、`oracle_crawler`、`r2`）が正しく
つながっていることを確かめます。それらが見ている下のシステムが今健全かどうかではありません。
インストールの直後と、ロールバックの後に毎回、デプロイした状態を信じる前に実行します：

```bash
poetry run python3 scripts/ops_smoke_check.py
```

終了コード 0 は、3 つのコンポーネントがすべて `scripts/ops_status_page.collect_all` から返り、
どれも共有の `scripts/ops_status.py` の契約に照らして妥当であることを意味します。インストール
した直後は `unknown` が想定どおりの状態で、それだけではチェックは失敗しません。1 つの
コンポーネントの `collector_error`（たとえば `gh` がまだ認証されていない、キャッシュのパスが
まだない）は失敗ではなく `WARN` の行として表示されます。直して再実行し、消えたことを確かめるか、
そのマシンで想定どおりなら（たとえば使い捨てのホストで `gh` の認証を設定していない）その
ままにします。終了コード 1 は、つながり自体が壊れていることを意味します。コンポーネントが
欠けている、想定外のものがある、または文書が契約の検証に通らない、のどれかです。

### ロールバック

どちらのユニットも普通の、冪等なインストールなので、ロールバックは[インストール](#インストール)
の手順を逆にたどることです：

```bash
sudo systemctl disable --now ops-status.service ops-alerts.timer
sudo rm -f /etc/systemd/system/ops-status.service \
           /etc/systemd/system/ops-alerts.service \
           /etc/systemd/system/ops-alerts.timer
sudo systemctl daemon-reload
sudo rm -f /etc/logrotate.d/ops-monitoring
```

これは `/etc/transit/ops-status.env` と `/etc/transit/ops-alerts.env`（シークレットはその
まま残るので、後で入れ直すときに新しいトークンは要りません）や、`/root/.ops-alert-state.json`
に保存したアラートの履歴（残しても安全です。次のインストールの最初のポーリングは、それを
白紙に戻すべきものではなく、普通の過去の状態として読みます）には触れません。どちらかを手で
削除するのは、トークンそのものをローテーションする必要があるか、壊れた状態ファイルを捨てる
必要がある場合だけです。

ロールバックの後は、*以前の*デプロイ済みのチェックアウトに対して[スモークチェック](#スモークチェック)
を実行し、3 つの収集器がそこでまだ動くことを確かめます。また
`journalctl -u ops-status.service -u ops-alerts.service --since "-10min"` で、ロールバックした
ユニットのはぐれたプロセスがまだ動いていないことを確かめます。

ユニットを取り除くのではなく特定の以前のコミットに戻すには、デプロイ済みのチェックアウトで
そのコミットをチェックアウトし、そのままスモークチェックの再実行に進みます。ロールバック先が
ユニットファイルより前でない限り、ユニットファイル自体を入れ直す必要はほとんどありません。

### ops-monitoring の PR での CI

ここに特別なことはありません。このハブは `AGENTS.md` の「Git and pull requests」の節にある
リポジトリ全体の CI の規則に従い、プッシュが CI を動かすかどうかの決め方は
`transit-app-gotchas` の「Git」の節が持ちます。

```bash
# What the gate reads. An EMPTY rollup means no run was triggered, not a pass.
gh pr view <number> --json statusCheckRollup
```

## データの保存期間

この表は、各ストアがデータをどれだけ保つかを述べる唯一の場所です。下のすべての削除スクリプトと
環境変数がこれを参照します。保存期間を変えるときは、ここと、それを守るものを一緒に変えます。

| ストア | 保存期間 | 守るもの | 設定 |
|---|---|---|---|
| R2 `rt/<id>/`（生の GTFS-RT のアーカイブ） | 1,825 日 | `oracle_cloud/v3/bin/prune-r2.sh` | `R2_RT_RETENTION_DAYS` |
| R2 `static/<id>/`（GTFS 静的の zip） | 3,650 日。各事業者の現在の時刻表は常に残す | `prune-r2.sh` | `R2_STATIC_RETENTION_DAYS` |
| R2 `vp/<id>/`（VehiclePositions のアーカイブ） | 180 日 | `prune-r2.sh` | `R2_VP_RETENTION_DAYS` |
| Oracle 上のコレクターのスプール（上のものの手元の写し） | RT と VP は 90 日、静的は 365 日。ほとんどのファイルは、R2 が写しを確認した時点でそれより早く消える | `oracle_cloud/v3/bin/prune.sh`、`spool-cleanup.sh` | `RETENTION_DAYS`、`STATIC_RETENTION_DAYS` |
| ClickHouse `updates`、本番 | 削除がオフ（既定）の間はすべての日。オンなら 400 日で、UTC の月単位で削除し、すべての日付が集計済みでない月は決して削除しない（下記） | `gtfs_pipeline.py prune-updates`（`pipeline/retention.py`） | `--days`（既定 400、定数 `UPDATES_RETENTION_DAYS`）。スイッチ `updates_prune_enabled` |
| ClickHouse `updates_live` | 3 日 | テーブルの TTL（`db/clickhouse/schema.sql`） | なし |
| ClickHouse `updates_filed`（付け替えた行） | `updates` に従う：まだ持っている日付 | `pipeline/refiled.py`：`updates` の行を書き換えるものはすべて、先に影響する日付を帳消しにし（`rows_rewritten`）、その行は事業者の次の analyze で消える | なし |
| ClickHouse `updates_filed_dates` | 無期限。日付の書き込みまたは帳消しごとに小さな行が 1 つ | なし | なし |
| ClickHouse `updates`、VPS の ML レプリカ | 同期したすべての日。ディスクに空きが要るまで | 手で間引く（`docs/features/ml-forecast.md`、「Trimming it」） | なし |
| Postgres `agg_*`（下の 1 つを除く） | 無期限。analyze は事業者の保存の下限（下記）より前の日付を作り直さない | 削除するものはない | なし |
| Postgres `agg_route_forecast_ml`（公開した ML の予測） | 各運行日から 14 日 | `pipeline/ml_forecast_ingest.py`、予測を取り込むたび（定数 `FORECAST_ML_RETENTION_DAYS`） | なし |
| ClickHouse の集計（`pipeline.ch_aggregates.COPIED_TABLES` と `INTERNAL_TABLES`） | 無期限、`agg_*` と同じ | 削除するものはない | なし |

プライバシーポリシーが定める個人データとログの保存期間は `pipeline/retention.py` にあり、API が
毎日それを守ります。

### この期間にする理由

- **R2 の生の RT と静的データ**は何年も保ちます。R2 は、ほかのすべてを作り直す元だからです。
  本番の `updates` は追いつき処理でここから作り直され、ML レプリカはここから再生し、ここは
  オープンデータセットの元でもあります。静的 zip が、それが受け持つリアルタイムの日より長く
  残るのは、再生がそれらの日の前に各時刻表の版を読み込まなければならないからです。
- **R2 の VehiclePositions** は、フィードの予測遅延を観測した通過と照らし合わせるために集めます
  （[予測の検証](features/prediction-validation.md)（英語））。180 日あれば検証 1 回とその
  再実行をまかなえ、車両の記述子を含むので、各日をそれより長くは残しません。観測した通過に
  基づく値の基準はそこまでしか遡れないので、それを作るときが、この保存期間を見直すときです。
- **本番の `updates`** は、削除をオンにすると 400 日を保ちます。レポートの最も広い期間が 1 年で、
  それに余裕を加えたものです。古い日は R2 から再生でき、それらから作った集計は無期限に残ります。
- **`agg_*` と ClickHouse の集計**は小さく、すべてのページが読むものなので、すべての履歴を
  保ちます。analyze は ClickHouse の集計を `agg_*` と同じ範囲から作り直し、Postgres に写します。
- Postgres の **ML の予測**は、これから先の日の予測のセルを埋めます。とうに過ぎた日の予測は
  そこで何の役にも立たないので、2 週間だけ保ちます。
- **VPS のレプリカ**は使い捨てで R2 から作り直すので、ディスクが決めます。再生で戻せるのは
  R2 がまだ持っているものだけです。

### 保存の下限と `updates` の削除

各事業者には**保存の下限**があり、常にある月の 1 日です。その前のすべての日付がなぜ確定して
いるのか、下限がどこにあるのかは `pipeline.retention.retention_floor` が述べます。運用者に
とっての意味は次のとおりです：

- 増分でも全体でも、どの analyze も、それらの日付の集計を、Postgres でも、ClickHouse の集計
  でも、フィード品質のスコアカードでも、消したり作り直したりしません。
- 手法や作成処理の変更は、下限以降の日付だけを作り直すので、古い集計は作られたときの手法の
  ままです。削除のたびにその時点の手法が記録され（`updates_pruned_months.method_version`）、
  期間が下限より前の日付に及ぶレポートやエクスポートは、その刻印にその手法を記します。本文で
  それらの日付に触れるのは、その手法が今のものでないか、記録されていない場合だけです。
- 後から補完や時刻の付け直しで下限より前に入った行は、決して集計されません。
- 下限より前の ClickHouse と Postgres の食い違いは、決して直されません。ClickHouse に移した
  テーブルは、下限より前の履歴を Postgres にだけ保ちます。
- `scripts/ch_agg_parity.py` は、下限のある事業者について、履歴全体の一致の確認を飛ばします。
  その台帳がもう日付ごとには `updates` と一致しないからです。

下限は、実際の削除だけが書く `updates_pruned_months` から来ます。何も削除していない事業者には
下限がなく、analyze はこれまでどおり動きます。削除のスイッチをオフにすると以後の削除は止まり
ますが、下限はすべて残るので、すでに削除した月の集計もそのまま残ります。

`prune-updates` が `updates` の UTC の 1 か月を削除するのは、その月全体が保存期間を過ぎていて、
その月に行を持つすべての事業者が `pipeline.retention.plan_updates_prune` の述べる保留を解いて
いる場合だけです。削除すると、それらの事業者の下限は翌々月の 1 日に上がります。1 月を削除
すると、下限は 3 月 1 日になります。そのとき 2 月の集計は、`updates` がまだその行を持っている
うちに確定します。ドライランは、各月を何が保留しているかを示します。1 つの保留は月全体に
かかり、事業者を名指ししません：

- 新しい下限の前日に入る読み取りが、まだ届きうる場合。その日の読み取りは下限の日の 08:00 JST
  まで届き続け、そのような月に届くのは短い `--days` の保存期間だけです。この保留は時間が
  たてば解け、analyze しても解けません。

ほかの保留は、それぞれ月を保留している事業者を名指しします：

- 論理削除されているか、`agencies` の行がないため、`analyze_all` が決して訪れない事業者。
- その月の、集計のない運行日。
- 新しい下限の日までの日付で、台帳がもう `updates` と一致しないもの。
- Postgres の写しと食い違う ClickHouse の集計。
- analyze がまだ適用していない時刻表や作成処理の変更、または作成後に有効な版が動いた日付。

これらはどれも、その事業者を analyze すれば解けます。例外は 2 つで、運用者がその事業者の行を
残すか削除するかを決めます：`analyze_all` が決して訪れない事業者と、事業者の下限より前の、
analyze が決して作らない集計のない日付です。

いずれかの事業者に下限ができると、マイグレーションの実行は、作り直せる集計をほかのすべての
テーブルと同じに扱います（`db.migrate.data_losing_tables`）。下限より前のそれらの行は、どの
analyze も戻さないからです。すべてのデプロイが実行する `migrate up` は、そのような行や列を
削除、truncate、drop する、analyze が埋める列を加える、またはそのようなテーブルを作る未適用の
マイグレーションを拒否し、何も適用しません。所有者が、それを実行するデプロイの環境で
`--allow-destructive-up VERSION` か `MIGRATE_ALLOW_DESTRUCTIVE_UP=V1,V2` で各バージョンを
名指しします。`migrate down` は、印の有無にかかわらず、そのような down マイグレーションを
`--force-destructive` なしには拒否します。

ライブのレポートは、読み取りの途中で削除が持ち去った行を欠いた答えを、決して返したり
キャッシュしたりしません。各ライブの読み取りは、スキャンの前と、レポートの最後のスキャンが
終わった後にもう一度、下限を確かめます（`pipeline.retained_reads`）。削除は常に下限を記録した
後なので、2 回目の確認で古い下限を見たレポートは、どの行も消える前に読み終えています。開始
より後ろに新しい下限を見たレポートは答えません：

- キャッシュするレポート、Ask のツール、日付のない系統ビューのための地図の日の探索は、答えを
  残したり返したりする前に確かめます。拒否されたら 1 回だけ計算し直すので、それらが導いた
  期間は新しい下限から始まります。要求された期間が、今では下限より前から始まるなら拒否されます。
- スナップショットは保存する前に確かめます。
- ほかの API リクエストは、応答を送る前に確かめ、下限より前のどの読み取りとも同じように
  拒否されます。

月を削除する実行は、新しい下限を記録し、最初の削除の前に
`pipeline.retention.LIVE_REQUEST_DRAIN_SECONDS` だけ待ちます。古い下限を確かめたライブの
レポートはほぼ必ずその間に終わるので、上の拒否はまれなままです。待ち時間が正しさを決める
わけではありません。待つあいだ、影響する事業者の取り込みのロックを持つので、それに出会った
analyze や昇格は、列に並ぶのではなく断られます。スタンドアロンのポーラーは日次のステップを
後で再試行し、cron ポークは `skipped` と記録され、CLI は終了します。`prune-updates` も同じく、
日次のステップがロックを持っていれば終了します。そのステップを避けて予定します：ポーラーの
もの（00:00 と 09:00 JST の少し後）か、Railway の 00:05 JST のポークです。何も削除しない実行は
待ちません。

`migrate up` は、何かを適用する前に、下限があるかどうかを 1 回だけ読むので、初めて下限を
記録する削除は、デプロイと重ねてはいけません。

途中で失敗した実行は、それまでに削除した行数を持つ `retention` の行を `pipeline_runs` に
残します。届かなかった月は `dropped_at` が空のまま `updates_pruned_months` に残ります。その
下限は有効で、次の実行が新しい行のもとでそれらを削除します。つまり `dropped_at` が空である
ことは、その行を書いた実行が削除を確かめなかったことしか意味しません。`updates` がまだその月を
持っているかは、ClickHouse の `system.parts` が示します。

`standalone` の Compose プロファイルで動く本番でオンにするには（`docs/deploy-standalone.md`）：

1. `pipeline/retained_reads.py` を加えたコミット以降の `main` に上げます
   （`docs/deploy-standalone.md` の 7 節）。それより古いビルドにも削除のコマンドはありますが、
   削除中の月についてライブの読み取りが答えるのを防ぐ再確認がありません。
2. ホストの crontab に `prune-updates` を、ポーラーの日次のステップと夜間のバックアップを
   避けた時刻で加えます。cron はホストのタイムゾーンを読みます。たとえば JST に設定した
   ホストでは：

   ```cron
   30 5 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py prune-updates >>"$HOME/transit-prune.log" 2>&1
   ```

   この手順で加えるまで crontab にはそれが入っていないので、スイッチだけで削除が動き出すことは
   ありません。
3. `docker compose --profile standalone exec app python gtfs_pipeline.py prune-updates --dry-run`
   を実行します。スイッチが何であっても、何も書きません。保存期間を過ぎた月を 1 つずつ挙げます。
   削除する月はそれぞれが設定する下限とともに、残す月はそれぞれを残させる事業者と日付とともに
   示します。名前の挙がった事業者は、先に analyze します。
4. `/admin/flags` から `updates_prune_enabled` をオンにするか、`.env` に
   `UPDATES_PRUNE_ENABLED=true` を設定して
   `docker compose --profile standalone up -d app` を実行します。
5. 最初の実行の後、ボードでその `retention` の行を確かめ、`updates_pruned_months` のその実行の
   行で `dropped_at` が設定されていることを確かめます。

Railway では代わりに、そのコミットを `production` に昇格させ、デプロイされた取り込みのジョブが
`ALTER TABLE updates DELETE` を実行しないことを確かめ（delete は下限を設定しないので、次の
analyze が、消した行の集計を消してしまいます）、そのジョブの `analyze_all` の後に
`python gtfs_pipeline.py prune-updates` を加えます（`docs/deploy-railway.ja.md` の手順 4）。
ドライラン、スイッチ、確認は同じです。

削除した月の行は、R2 からの再生でしか戻りません。その集計には再生は要りません。
