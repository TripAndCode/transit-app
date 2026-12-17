# 気象観測点の登録手順書

[English](weather-station-runbook.md) | 日本語

事業者ごとに、雨の日と晴れの日の遅延比較を有効にする運用手順です。事業者に観測点を割り当てるとき、または要因画面の降雨パネルが空のままのときに読んでください。

## 観測点を人が選ぶ理由

運行区域を代表する観測点は、地理を見て決めるものです。GTFS からは決まりません。峠をまたいで走る事業者なら、営業所が海沿いの観測点に近くても、内陸の観測点を選びたいことがあります。

- `agency_weather_stations` は運用者が手で登録します。`ridership_weights` や `route_performance_standards` と同じ扱いです。エージェントやパイプラインはこのテーブルに書き込みません。開発用データベースは、エージェントからは参照専用のままです。
- 行のない事業者には気象の数値が出ません。`/weather_delay` は `available: false` を返します。最寄りの観測点を推測して当てはめることはしません。

## 手順 1: 観測点 ID を調べる

気象庁は AMeDAS の観測点一覧を `https://www.jma.go.jp/bosai/amedas/const/amedastable.json` で公開しています。5 桁の観測点 ID をキーにした 1 つの JSON オブジェクトです。

```json
"31312": {
  "type": "A",
  "elems": "11111111",
  "lat": [40, 49.3],
  "lon": [140, 46.1],
  "alt": 3,
  "kjName": "青森",
  "knName": "アオモリ",
  "enName": "Aomori"
}
```

- `kjName` で、運行区域に最も近い市町村を探します。キー（この例では `31312`）が観測点 ID です。
- ID はちょうど 5 桁の数字です。`pipeline/weather.py` の `_STATION_ID_RE` は、それ以外を URL を組み立てる前に拒否します。
- 降水量を観測していれば、どの種別の観測点でも使えます。取り込むのは降水量と気温だけです。気温を観測しない観測点でも行は作られ、気温の列が NULL になります。
- 観測点名には `kjName` を使います。

## 手順 2: agency_id を調べる

ただの `SELECT` です。対象のデータベースに対して自分で実行してください。

```sql
SELECT agency_id, agency_name FROM agencies WHERE agency_name ILIKE '%<name>%';
```

## 手順 3: 行を挿入する

```sql
INSERT INTO agency_weather_stations (agency_id, station_id, station_name, source, note)
VALUES (<agency_id>, '<station_id>', '<station_name>', 'jma_amedas', '<note>');
```

- `note` は公開されます。`/weather_delay` は、ログインしているかどうかに関係なく、どの呼び出し元にもそのまま返します。この観測点がなぜ運行区域を代表するのかを書いてください。契約条件、連絡先、職員の名前は書かないでください。
- 青森市バスを観測点 `31312` に割り当てたときの `note` の例です。
  「青森市バスの運行区域は青森市街地に集中しており、青森地方気象台（AMeDAS 31312・青森）が最も近い代表観測点のため採用。」
- `source` の既定値は `'jma_amedas'` です。取り込みが扱う取得元はこれだけです（`WEATHER_SOURCE`）。
- `agency_id` が主キーなので、観測点は事業者ごとに 1 つです。複数の事業者が同じ観測点を使うのは問題ありません。
- 事業者の観測点を変えるときは、挿入ではなく更新します。

  ```sql
  UPDATE agency_weather_stations
  SET station_id = '<station_id>', station_name = '<station_name>', note = '<note>'
  WHERE agency_id = <agency_id>;
  ```

スタンドアロン構成では、SQL を `docker compose --profile standalone exec standalone-db psql -U transit transit` から実行します。

## 手順 4: 取り込みを有効にする

`weather_ingest_enabled` フラグの既定はオフです。気象庁からの取得はすべてこのフラグで切り替わります。要因画面の「雨天時と晴天時の平均遅延」パネルの表示も同じフラグです。スイッチは全事業者で 1 つです。取り込みが取得するのは、削除されていない事業者の行が指す観測点だけです。そのため、事業者ごとに範囲を絞る必要はありません。

- `/admin/flags` でオンにします。再起動は要りません。
- または、環境変数に `WEATHER_INGEST_ENABLED=true` を設定して再起動します。フラグのページで設定した上書きは環境変数より優先されます。どちらが効いているかは、ページの「ソース」列で確認できます。

フラグをオフに戻すと、取得が止まり、パネルが隠れます。保存済みの行は残ります。

## 手順 5: 取得を続ける

気象庁が公開しているのは直近 5 日分だけです（`PUBLICATION_WINDOW_DAYS`）。取得する前に 5 日を過ぎた日は、二度と取れません。少なくとも 5 日に 1 回は取り込みを走らせてください。当日分は取得せず、前日までの丸一日ずつを取得します。

- **フル構成:** 定期実行の `POST /internal/cron/ingest` が、フィードの取り込みのあとに気象の取得を行います。時間の上限は `CRON_INGEST_BUDGET_SEC` です。気象を取得するのは全事業者を対象にした呼び出しだけです。事業者を絞った実行、集計だけの実行、管理画面のボードから始めた実行では取得しません。
- **スタンドアロン構成:** 定期実行の仕組みがありません。ホストの crontab に毎日の行を追加します。パスはこのチェックアウトに置き換えてください。

  ```cron
  30 6 * * * cd /path/to/transit-app && PATH=/usr/local/bin:/usr/bin:/bin docker compose --profile standalone exec -T app python gtfs_pipeline.py ingest_weather >>"$HOME/transit-weather.log" 2>&1
  ```

- **すぐに過去分を取る:** `make ingest-weather` を実行します。書き込むので、運用者の作業です。Makefile が読む `.env` は環境変数の前置きより優先されるので、変数はターゲットのあとに書きます。

  ```bash
  make ingest-weather DAYS=5 DATABASE_URL=<対象データベースの URL>
  ```

5 を超える `DAYS` は 5 に切り詰められます。実行のたびに `pipeline_runs` に `weather` の行が記録されます。失敗した観測点が 1 つでもあれば、コマンドは終了コード 1 で終わります。

## 動作の確認

どれも読むだけです。

- 次の定期実行か過去分の取得のあとで、その観測点の行が `weather_daily_observations` に入ります。
- ログに `weather: wrote N of M station-days examined` が出ます。`weather: ingest disabled (source=...); skipping weather ingest` が出た場合、source は `override`（フラグのページ）か `env (WEATHER_INGEST_ENABLED)` です。
- 期間内の運行日が 1 日でも観測値と対応すると、`GET /api/{agency_id}/weather_delay` が `available: true` を返します。始めのうちは `low_confidence: true` が付きます。雨の日と晴れの日の両方に十分な日数とサンプルがたまると外れます（`pipeline/reports/weather.py`）。

## コードの場所

- `db/migrations/0042_weather_observations.up.sql`: 2 つのテーブルと、観測点のテーブルを手で登録する理由。
- `pipeline/weather.py`: 取得、フラグの確認、`ingest_weather()`。
- `pipeline/reports/weather.py`: `/weather_delay` の雨天と晴天の比較。
- `api/routers/internal.py`: 定期実行の `_run_weather_ingest`。
- `gtfs_pipeline.py`: `make ingest-weather` が呼ぶ CLI の `cmd_ingest_weather`。
