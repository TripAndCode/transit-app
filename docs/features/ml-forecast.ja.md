# ML ワークベンチ（VPS）

[English](ml-forecast.md) | 日本語

**凍結中。** 遅延予測はコードに残しますが、新しい開発は行いません。理由は [利用者と役割](audience.ja.md#凍結された機能)にあります。

VPS では、収集した履歴のレプリカと、その上で動く遅延予測のジョブを動かします。レプリカを運用するとき、公開した予測がアプリに届く経路に手を入れるときに読んでください。

## レプリカ

- R2 から作り直すものです。開発用のストアでも本番でもなく、書き込みを受けます。失っても同期し直せば戻ります。履歴がすべてそろっているのは R2 だけです。
- `deploy/vps/compose.yml` が `transit-ml` プロジェクトとして動かします。サービスは `ml-pg` と `ml-ch` で、ループバックのポート 15432 と 18123 で待ち受けます。`db` や `clickhouse` と違う名前にしているのは、開発データベースのガードが開発用のストアと取り違えないようにするためです。
- 最初の同期は R2 のすべてのアーカイブを再生するので、数時間かかります。その後は、毎晩の実行が確定したアーカイブだけを足します。同期が動かすのは `ingest` と `load_static` だけで、`analyze_all` は動かしません。

## ジョブとセットアップ

- ジョブはどれも `deploy/vps/systemd/` の systemd ユニットです（同期、週次のバックテストと学習、日次の予測、日次のバリデータのサンプル）。タイマーは `Persistent=true` なので、止まっていた間の実行は起動時に追いつきます。入口は `ml/cli.py` にあります。
- `deploy/vps/env.example` を `/etc/transit-ml/env`（root、モード 600）にコピーします。R2 のトークンは別々に 2 つ必要です。`transit-archives` 用は読み取り専用、`transit-ml` 用は読み書きです。そのあと、`/root/transit-app` で root として `bash deploy/vps/bootstrap.sh` を実行します。何度実行しても安全です。

## 運用

同期の完了リスト `/var/lib/transit-ml/sync-state.json` には、レプリカに入りきったアーカイブが並びます。同期は `--strict` で動くので、取り込めないファイルは失敗し続けます。ログの行を読んだら、そのアーカイブのキーを手で完了リストに足し、その事業者を先へ進めます。読み込めない静的アーカイブは、タイマーの同期が動いていないときに、手動で `ml.cli sync ... --skip-static <キー>` を一度だけ実行します。

**止めるには：** `systemctl stop 'transit-ml-*.timer'`。

**最初から作り直すには：** タイマーを止めてから、次を実行します。

```
docker compose -f deploy/vps/compose.yml --env-file /etc/transit-ml/env down
docker volume rm transit-ml_ml_pg transit-ml_ml_ch
```

そのあと、完了リストを削除して、ブートストラップをもう一度実行します。開発データベースのフックが `down --volumes` を止めるので、ボリュームは名前で消します。

ディスクを空けるには、`ml-ch` の `updates` から古い月を落とします（`ALTER TABLE updates DROP PARTITION 202603`）。落とした月を戻すには、作り直しが必要です。

## 予測がアプリに届くまで

アプリの取り込みの巡回（`POST /internal/cron/ingest`）が、`transit-ml` バケットから予測、評価、バリデータの要約を読み、Postgres に入れます。コードは `pipeline/ml_forecast_ingest.py`、`ml_evaluation_ingest.py`、`rt_validation_ingest.py` です。

- API は、全事業者を通して `generated_at` が最も新しい行だけを読みます。手動の `ml.cli predict --agency <id>` のような一部だけの公開を取り込むと、次の全事業者分の公開まで、ほかの事業者の予測がすべて隠れます。
- `ml_forecast` のフラグ（`pipeline/flags.py`、既定はオフ）が、`/forecast/heatmap` と `/forecast/overview` にこれらの行を出すかを決めます。オフでもテーブルは埋まります。
- `make ingest-ml` は、同じ文書を `.env` が指すデータベースに取り込みます。書き込みを伴うので、`AGENTS.md` の開発データベースの規則のもとでは運用者の作業です。
