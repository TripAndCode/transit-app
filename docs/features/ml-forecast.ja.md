# ML ワークベンチ（VPS）

[English](ml-forecast.md) | 日本語

**凍結中。** 遅延予測はコードに残しますが、新しい開発は行いません。理由は [利用者と役割](audience.ja.md#凍結された機能)にあります。

このページでは、VPS のレプリカと、その上で動く遅延予測のジョブを説明します。レプリカを運用するとき、
`deploy/vps/` のジョブを変えるとき、公開した予測がアプリに届く経路に手を入れるときに読んでください。

## レプリカ

VPS には、収集した履歴のレプリカがあります。R2 から作り直すものです。

- 開発用のストアでも本番でもありません。書き込みは想定どおりで、失っても同期し直せば戻ります。
- 履歴がすべてそろっているのは R2 だけで、[保存期間の表](../ops-monitoring-deploy.ja.md#データの保存期間)に
  ある期間までさかのぼれます。そのすべてをクエリできる写しは、このレプリカだけです。
- `deploy/vps/compose.yml` は、これを `transit-ml` プロジェクトとして動かします。サービスは `ml-pg` と
  `ml-ch` で、ループバックのポート 15432 と 18123 で待ち受けます。`db` や `clickhouse` と違う名前に
  しているのは、開発データベースのガードが開発用のストアと取り違えないようにするためです。
- 最初の同期は R2 のすべてのアーカイブを再生するので、数時間かかります。その後は、毎晩の実行が
  確定したアーカイブだけを足します。
- 同期が動かすのは `ingest` と `load_static` だけです。ここでは `agg_*` を読まないので、`analyze_all` は動かしません。

## 動作するジョブ

各ジョブは `deploy/vps/systemd/` の systemd ユニットです。タイマーはすべて `Persistent=true` なので、
停止中に逃した実行は起動時に追いつきます。

| タイマー（Asia/Tokyo） | ジョブ | 出力 |
|---|---|---|
| 毎日 09:40 | `scripts/rt_validate_sample.py` | 事業者ごとに、前日についての GTFS-RT バリデータの所見。`transit-ml` バケットに置きます（[GTFS-RT バリデータのサンプル](#gtfs-rt-バリデータのサンプル)） |
| 毎日 10:30 | `ml.cli sync` | 確定した R2 のアーカイブを、時系列の順にレプリカへ再生します |
| 日曜 04:00 | `backtest` → `train-eval` → `report` → `train` → `publish-eval` | バックテスト、HTML のレポート、基準を満たした場合の新しいモデル、その週の評価サマリー（R2） |
| 日曜の連鎖のあと | `ml.cli live-score --publish` | [ライブスコアカード](#ライブスコアカード)。連鎖の `OnSuccess=` と `OnFailure=` が起動します |
| 毎日 11:00 | `ml.cli predict` | 翌週分の予測。最新の公開として R2 にアップロードします |

- **連鎖の順序。** `train` は `report` のあとに動くので、モデルの公開に失敗してもレポートは出ます。
  `publish-eval` は最後に動くので、サマリーのアップロードに失敗しても、採用したモデルは止まりません。
  `train` は不採用の週も終了コード 0 で終わるので、サマリーはその週も出ます。
- **監視。** `deploy/vps/run-with-ping.sh` が、ジョブごとの `HC_PING_URL_<NAME>` を使って healthchecks.io に
  報告します。URL が未設定のジョブは、報告なしで動きます。

## セットアップ

1. `deploy/vps/env.example` を `/etc/transit-ml/env`（root、モード 600）にコピーして埋めます。R2 のトークンは別々に二つ要ります。
   - `transit-archives` に限った読み取り専用のトークン（`OBJECT_STORE_*`）。`sync` が読みます。
   - `transit-ml` に限った読み書きのトークン（`ML_STORE_*`）。`train`、`predict`、`publish-eval`、
     `live-score`、バリデータのサンプルが公開に使います。

   公開するジョブは、`transit-archives` を最後に読んだあと、自分の短命なプロセスの中でだけ書き込み用の
   組に切り替えます。`sync` がそれを持つことはありません。
2. `/root/transit-app` で、root として `bash deploy/vps/bootstrap.sh` を実行します。何度実行しても安全です。
   スタックを起動し、Poetry の `main` と `ml` のグループを `.venv` に入れ、スキーマを適用し、事業者を
   登録し、バリデータのイメージを取得して、タイマーを有効にします。

## 運用

週次のレポートは SSH のトンネル越しに見ます。実行したら http://localhost:8000 を開きます。

```
ssh -L 8000:127.0.0.1:8000 root@<vps> 'cd /var/lib/transit-ml/reports/latest && python3 -m http.server 8000 --bind 127.0.0.1'
```

同期の完了リスト `/var/lib/transit-ml/sync-state.json` には、レプリカに入りきったアーカイブが並びます。
落とし穴の多くは、ここから来ます。

- **同期が失敗すると**、その事業者のそれ以降の日は次の実行に回ります。
- **リアルタイムのアーカイブ**は、その UTC の日が終わった翌日（日本時間）まで完了リストに入りません。
  完了として数えるのは、確定したアーカイブだけです。
- **読み飛ばしたファイル。** 同期は ingest を `--strict` で動かすので、ファイルを一つでも読み飛ばすと
  その処理は失敗し、次の実行で再び試します。壊れたメンバーのように取り込めないファイルは、失敗し続けます。
  ログの行を読んだら、そのアーカイブのキーを手で完了リストに足し、その事業者を先へ進めます。
- **最初の時刻表より前のリアルタイム。** `ingest` は時刻表を読み込んでいない事業者を拒み、終了コード 78 で
  終わります。そのため、R2 のリアルタイムの日が最初の静的アーカイブより前に始まる `static_join` の事業者は、
  毎回最初のリアルタイムの処理で止まり、時刻表がいつまでも読み込まれません。その早い時期の
  リアルタイムのキーを、手で完了リストに足してください。それらの日は、覆う時刻表がないので
  レプリカに入りません。
- **読み込めない静的アーカイブ**（zip として保存されたエラーページなど）は、毎回その事業者の時系列を
  止めます。失敗の内容を読んだら、手動の同期を一度だけ実行して、その時刻表を飛ばします。
  `/root/transit-app` で root として、ユニットと同じ環境変数を読み込み、`transit-ml-sync.service` と同じ
  `--state` と `--work` のパスを渡します。実行のたびに完了リスト全体を書き直すので、タイマーの同期が
  動いていないときに実行してください。

  ```
  set -a; . /etc/transit-ml/env; set +a; /root/transit-app/.venv/bin/python -m ml.cli sync --state /var/lib/transit-ml/sync-state.json --work /var/lib/transit-ml/work --skip-static <キー>
  ```

  そのアーカイブは取得せずに完了として記録され、その事業者のそれ以降の日は一つ前の時刻表で再生されます。
  このフラグなしに飛ばすことはないので、判断は常に運用者がします。
- **最初から再生し直す。** タイマーを止め、スタックを落とし、ボリュームを名前で消し、完了リストを
  削除して、ブートストラップをもう一度実行します。共通の開発データベースのフックが、どの compose
  プロジェクトでも `down --volumes` を止めるので、ボリュームは名前で消します。

  ```
  docker compose -f deploy/vps/compose.yml --env-file /etc/transit-ml/env down
  docker volume rm transit-ml_ml_pg transit-ml_ml_ch
  ```

## データの増え方

- レプリカは同期した日をすべて残し、期限切れにはしません。ClickHouse は `updates` を 1 行あたり
  数バイトに圧縮します。
- Postgres は、収集処理がアーカイブした時刻表の版ごとに増えます。
- ほかに溜まるものはありません。ダウンロードは同期の処理ごとに消し、ClickHouse 自身のログは
  `deploy/vps/clickhouse/config.d/` で期限を設けるか止めています。レポートは毎回前のものを置き換えます。

## 容量を減らす

R2 には何年分もの履歴があるので、ディスクに空きが要るときは、古い履歴をレプリカから外してかまいません。
`updates` は `captured_at` の UTC の月で分割しているので、月ごとの削除は書き直しではなく、
メタデータの操作で済みます。`ml-ch` サービスの `clickhouse-client` で実行します。

```
ALTER TABLE updates DROP PARTITION 202603
```

完了リストにはそれらのアーカイブが残るので、毎晩の同期は外した月を読み直しません。外した月を
戻すには、最初から再生し直します。再生では、各時刻表の版を、それが適用される日より先に読み込む必要があるためです。

## GTFS-RT バリデータのサンプル

`transit-ml-validate` は一日に一度、MobilityData の GTFS Realtime バリデータを、各事業者の前日（日本時間）の
アーカイブ済み TripUpdate のうち 1 時間分に当てます。完全な仕様は `scripts/rt_validate_sample.py` の
docstring にあります。要点は次のとおりです。

- **入力。** その日のリアルタイムのアーカイブから 09:00〜10:00（日本時間）のポーリング。時刻表は、
  その日以前の日付で最も新しいものを、GTFS の中心となるファイルだけに絞って使います。
- **バリデータ。** 公式のイメージを、ダイジェストで固定して使います（`IMAGE`）。ネットワークなしで、
  スクリプトが決めたメモリ・CPU・時間の上限の中で動きます。このプロジェクトは版付きのリリースを
  出していないので、各サマリーにイメージのダイジェストと jar の sha256 を記録します。
- **出力。** 事業者と日ごとに一つのサマリーを、`transit-ml` の `validation/<id>/<YYYYMMDD>.json` に置きます。
  `status`（`ok`、`no_archive`、`no_timetable`、`validator_failed` のいずれか）と、ルールごとの発生件数を持ちます。
- **失敗。** ある事業者の失敗は、そのサマリーの状態になるだけです。ジョブ自体が失敗するのは、どの事業者の
  サマリーも `ok` で公開できなかったときだけです。実行の持ち時間（`RUN_BUDGET_SEC`）があるので、
  時刻どおりの実行は 10:30 の同期とぶつかりません。

Docker のない開発機で過去の日を確かめるときは、イメージの jar を `--jar` でローカルの Java に渡し、
`--date` と `--no-upload` を付けます。`--dry-run` は R2 の一覧だけから計画を表示します。

## ベースラインとモデル

- **B0** は季節ナイーブのベースラインです。予測する日の前 28 日間の、同じ系統・曜日・時間の平均です
  （`ml/baselines.py`）。アプリが示す予想の遅延とは別物なので、B0 に対するスキルは、アプリの表示より
  どれだけ良くなったかを測るものではありません。
- **モデル。** 便ごとの遅延を予測する LightGBM の分位点モデルで、すべての事業者の便で学習します
  （`ml/models.py`、`ml/training.py`）。点予測は、既定では中央値のモデルのものです（`DEFAULT_POINT`）。
  公開したモデルの `meta.json` が、採用時の点予測の種類を記録し、`predict` はそれに従います。
- **履歴が短い事業者。** 区切りの日より前の履歴が `MIN_MODEL_DAYS` に満たない事業者は B0 のままにし、
  レポートがその事業者を挙げます。
- **採用**（`ml/adoption.py`）。モデルが B0 に代わるのは、全体で B0 を `MIN_SKILL` 以上上回り、B0 より悪い
  事業者が一つもなく、区間が便の割合を `COVERAGE_RANGE` の範囲で収めるときだけです。`train` は、判定した
  バックテストが記録したパラメータそのままで公開するモデルを学習します。基準を満たさない週は、
  すでに公開しているモデル（なければなし）を出し続けます。

特徴量、区間、評価の期間は、これらのモジュールの docstring にあります。

### バリアントの比較

バックテストで比べられる学習の方式は `ml.compare.FITS` にあります。バリアント一つが `train-eval` の
1 回分で、そのぶんメモリの山があります。一度に一つのプロセスで、タイマーの時間帯を避けて実行します。
すべてのバリアントが同じ起点で評価されるよう、レプリカの同じスナップショットから動かします。

```
cd /root/transit-app && set -a && . /etc/transit-ml/env && set +a
nice .venv/bin/python -m ml.cli snapshot-runs --out <ディレクトリ>/runs.parquet
nice .venv/bin/python -m ml.cli variant-eval --runs <ディレクトリ>/runs.parquet --fit base --point mean --point q50 --out-dir <ディレクトリ>/variants
nice .venv/bin/python -m ml.cli variant-eval --runs <ディレクトリ>/runs.parquet --fit clip --point mean --point q50 --out-dir <ディレクトリ>/variants
nice .venv/bin/python -m ml.cli variant-eval --runs <ディレクトリ>/runs.parquet --fit huber --point mean --out-dir <ディレクトリ>/variants
nice .venv/bin/python -m ml.cli compare --dir <ディレクトリ>/variants
```

`compare` は、異なる起点で評価したバリアントどうしの比較を拒みます。結果は `comparison.json` と
`comparison.md` としてバリアントの横に書き、`--baseline` のバリアントと比べます。既定は公開中の方式です。

## 予測の公開

- **モデル。** 採用したモデルは、R2 の `models/<version>/` に、`models/latest.json` の参照と一緒に置きます。
  版は学習の区切りの日付です。そのあとで初めて `/var/lib/transit-ml/model` を置き換えるので、
  どの予測も R2 にあるモデルを指します。
- **予測。** `predict` は `/var/lib/transit-ml/model` を読み、先の `HORIZON_DAYS` 日分を予測します。
  未来には観測した便がないので、各対象日の便は、同じ日種別の最近の完全な日から写します
  （`ml.features.template_future_runs`）。
- **予測しない日。** 写せる日がない対象日は予測しません。フィードが止まった事業者も予測しません。
  `static_join` の事業者では、新しい時刻表が適用される日を差し控え、アップロードの `manifest.json` の
  `withheld` に挙げます（`withhold_changed_timetable`）。
- **バックテストとの違い。** バックテストは写さず、実際に走った便で評価します。そのため、写した便が
  外れた日は、バックテストには現れないスキルの損失をライブの予測にもたらします。

## 予測がアプリに届くまで

アプリの取り込みの巡回（`POST /internal/cron/ingest`、`api/routers/internal.py`）は、`transit-ml` バケットから
四つのものを読みます。各段階は個別に守られているので、一つが失敗してもほかは飛ばしません。

| R2 のキー | テーブル | モジュール |
|---|---|---|
| 最新の公開予測 | `agg_route_forecast_ml` | `pipeline/ml_forecast_ingest.py` |
| `evaluations/<run_date>/summary.json` | `ml_evaluations` | `pipeline/ml_evaluation_ingest.py` |
| `evaluations/<run_date>/live.json` | `ml_live_evaluations` | `pipeline/ml_evaluation_ingest.py` |
| `validation/<id>/<YYYYMMDD>.json` | `rt_validation_daily` | `pipeline/rt_validation_ingest.py` |

- **上書きして、最新だけを読む。** 予測の行は事業者・系統・日付・時間ごとに上書きし、日付が古くなったら
  削除します。最新の公開が外した枠には古い行が残るので、API は `generated_at` が最も新しい行だけを
  読みます（`api/routers/reports.py` の `_ML_FRESH_ROWS`）。
- **公開は全事業者分だけにする。** 「最も新しい」はすべての事業者を通して決まります。手動の
  `ml.cli predict --agency <id>` のような一部だけの公開を取り込むと、次の全事業者分の公開まで、
  ほかの事業者の予測がすべて隠れます。
- **フラグ。** `ml_forecast` のフラグ（`pipeline/flags.py`、既定はオフ）が、`/forecast/heatmap` と
  `/forecast/overview` で、季節のベースラインの上にこれらの行を出すかを決めます。オフでもテーブルは
  埋まりますが、API は読みません。
- **信頼できない文書。** JSON でない、`schema` が違う、項目が欠けている、有限でない数値を含む、という
  サマリーやスコアカードは取り込まず、理由ごとに件数を数えます。

ローカルでは、この巡回は動きません。`make ingest-ml` が、同じ四種類の文書を、`.env` の `DATABASE_URL` が
指すデータベースに取り込みます。`ML_STORE_*` は読み取り専用のトークンで足ります。書き込むので、
`AGENTS.md` の開発データベースのルールに従う運用者の作業です。巡回と違い、変数の欠落、読めない公開、
上書きの失敗では 0 以外の終了コードで終わります。

### ライブスコアカード

`ml.cli live-score` は、直近 28 日に公開したすべての予測を、実際に走った便と比べて評価します。対象日が
レプリカで確定してから評価します。評価する枠ごとに、三つの値を比べます。公開した点予測、同じモデルに
写した便ではなく実際の便を与えた反実仮想、そして B0 です。

- ライブと反実仮想の差が、写すことの損失です。
- 反実仮想と B0 の比較が、モデル自身のスキルです。

レプリカは読むだけで、書くのは `--out` だけです。`--publish` を付けると、その週の `summary.json` の横に
`live.json` もアップロードします。管理者向けのモデル評価のページは、最新のものを
「公開した予測の成績（直近4週）」のカードに出します。経路は `GET /api/ml/evaluations` です。

## コードの場所

- `deploy/vps/`：compose のスタック、`bootstrap.sh`、`env.example`、systemd のユニット。
- `ml/cli.py`：各ジョブの入口。完了リストの処理は `ml/sync.py` にあります。
- `scripts/rt_validate_sample.py`：バリデータのサンプル。
- `pipeline/ml_forecast_ingest.py`：アプリ側の予測の取り込み。
- `api/routers/reports.py`：予測のエンドポイントが読む場所。
