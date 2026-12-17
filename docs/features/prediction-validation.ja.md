# 予測の検証

[English](prediction-validation.md) | 日本語

アプリが出す遅延の数値は、すべてフィードの予測で、刻印には値の基準 `feed_prediction` と記されます。ベンダーの予測は、バスの実際の動きより早めにも遅めにも外れることがあり、外れ方はフィードごとに違います。このページでは、そのずれをアーカイブした車両位置と比べて測る方法と、結果の扱いを書きます。

## 何を比べるか

`scripts/validate_vp_predictions.py` は、車両の軌跡から各便が停留所を通過した時刻を組み立て、停留所での出来事ごとにアプリが採用した値と突き合わせます。手法はモジュールの docstring に書いてあります。読むのは R2 の `rt/`、`vp/`、`static/` で、データベースは読みません。

TripUpdates の読み方は static_join 方式と同じです。そのため、使えるのは、収集基盤が VehiclePositions をアーカイブしている static_join のフィードだけです。対象のフィードは収集ホスト上の `etc/vehicle_positions.tsv` に並んでいて、ひな形は `oracle_cloud/v3/etc/vehicle_positions.tsv.example` です（[VehiclePositions のアーカイブ](../ops-monitoring-deploy.ja.md#vehiclepositions-のアーカイブ)）。

レポートには、誤差（採用した遅延から観測した遅延を引いた値）の MAE、偏り、90 パーセンタイルと、観測した通過があった出来事の数が出ます。どれも予測の先行時間、時間帯、時刻の基準点ごとにも分けて出し、通過のない出来事にはその理由を添えます。定時率も 2 通り出ます。採用した遅延からのものと、観測した遅延からのものです。この差が、予測によってプロダクトの数値がどれだけ動くかを示します。

## 実行する

`--fetch` を使うときは、R2 の読み取り用の認証情報を環境変数に設定します。`AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`OBJECT_STORE_BUCKET`、`OBJECT_STORE_ENDPOINT` です。

```bash
poetry run python scripts/validate_vp_predictions.py --agency <id> \
    --from YYYY-MM-DD --to YYYY-MM-DD --archives <dir> --fetch
```

- `--archives` は R2 と同じ構成のローカルのミラーで、`--fetch` は足りないものをダウンロードします。
- レポートは `~/.cache/transit-app/vp-validation/<id>/<FROM>_<TO>.json` に出力され、隣に Markdown の表もできます。
- R2 は `vp/` を `R2_VP_RETENTION_DAYS` の間だけ残します（`oracle_cloud/v3/bin/prune-r2.sh`）。それより古い日は検証できません。

ずれは測った時期の結果で、定数ではありません。コードやドキュメントには書きません。フィードのベンダーや予測の仕組みが変わったとき、別のフィードで VehiclePositions のアーカイブが始まったときは、検証をやり直してください。

## 記録する

`scripts/record_prediction_validation.py` は、レポートの件数を `prediction_validations` に書き込みます。割合ではなく件数で持つので、どこで読んでも同じ元データから率を計算できます。

```bash
poetry run python scripts/record_prediction_validation.py \
    ~/.cache/transit-app/vp-validation/<id>/<FROM>_<TO>.json [...] [--apply]
```

- 書き込み先は `DATABASE_URL` が指すデータベースで、`.env` は読みません。運用者の作業です。`--apply` を付けない限りドライランです。
- 次のものは受け付けません。チェックアウトと違う `SCHEMA` で作ったレポート、必要なアーカイブや時刻表が欠けていたレポート、観測した通過が 1 つもないレポート、同じ事業者と期間のレポートが 2 つある場合です。

## 定義の刻印に出ること

対象範囲の時刻表を示す定義の刻印（`stamp_build`）には、事業者ごとに最新の検証が付きます。期間、定時の範囲、採用した遅延による定時率が観測した値より何ポイント高いか低いかです。検証の記録がない事業者には、この行が付きません。刻印の項目は [analysis-tab.ja.md](analysis-tab.ja.md) にあります。

## 事業者比較での扱い

ずれの大きさはフィードごとに違い、フィード自身のデータをいくら確かめても見えません。予測の遅延で事業者を順位づけると、運行の良し悪しではなく、各フィードの予測の偏りを並べることになります。そのため比較可能性の判定は、値の基準が `PREDICTED_VALUE_BASES` に入っている数値を順位づけず、理由として `predicted_basis` を返します（[network-tab.ja.md](network-tab.ja.md#比較可能性の判定)）。協議会レポートも同じ判定です。系統の成績表は事業者を並べないので、系統の評価を続けます。

観測した通過から作る基準なら、この集合には入りません。そうした基準のために VehiclePositions の取得は続けていて、取得の[止め方](../ops-monitoring-deploy.ja.md#止める)は、その基準をあきらめたときにだけ使います。
