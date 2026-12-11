# 気象観測点の登録手順書

[English](weather-station-runbook.md) | 日本語

1 つの事業者について、雨天と晴天の遅延比較（`/weather_delay`、`pipeline/reports/weather.py` を参照）を有効にするための運用者向け手順書です。これは手作業の、ドキュメントのみの手順です。`agency_weather_stations` は意図的に運用者が手で登録します。`ridership_weights`（マイグレーション 0035）や `route_performance_standards`（マイグレーション 0041）と同じ方針で、理由は `db/migrations/0042_weather_observations.up.sql` に書かれています。エージェントや自動化されたパイプラインがこのテーブルへ書き込むことはなく、この文書も書き込みません。ここでは、運用者が自分の対象データベースに対して手で実行する SQL だけを説明します。エージェントが開発用データベースへ書き込むことはありません。手順を試すときは、使い捨ての Postgres（`:5544/transit_test`）に向けてください。

## なぜ手作業なのか

事業者の運行区域を代表する観測点を選ぶのは、地理と観測点の立地に関する判断であり、GTFS から導けるものではありません。たとえば峠をまたぐ事業者は、営業所が沿岸の観測点に近くても内陸の観測点を選びたい場合があります。`agency_weather_stations` に行がない事業者には、天候の指標は一切付きません（`/weather_delay` は `available: false` を返します）。最寄りの観測点を黙って推測することはありません。

## 手順 1 — 気象庁 AMeDAS の観測点 ID を調べる

気象庁は AMeDAS の全観測点の一覧を `https://www.jma.go.jp/bosai/amedas/const/amedastable.json` で公開しています。5 桁の観測点 ID をキーとする 1 つの JSON オブジェクトで、各項目は次のような形です。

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

適切な観測点を探す手順は次のとおりです。

1. JSON を取得し、`kjName`（観測点の漢字名）で、事業者の運行区域に最も近い市町村を検索します。
2. 該当するオブジェクトの最上位のキー（例: `31312`）が観測点 ID です。これを `agency_weather_stations.station_id` に入れます。ちょうど 5 桁でなければならず、それ以外は `pipeline/weather.py` の `_STATION_ID_RE` が、取得 URL を組み立てる前に拒否します。
3. `type` を確認します。4 要素観測点（type `A`）は降水量・気温・風・日照を観測し、それ以外の種別は観測項目がより限られます。`pipeline/weather.py` が読むのは降水量と気温だけなので、少なくとも降水量を観測する種別であれば使えます。ただし、降水量を観測して気温を観測しない観測点では、`temp_avg_c`・`temp_max_c`・`temp_min_c` が `NULL` のまま行が作られ、拒否はされません。
4. `kjName` を `agency_weather_stations.station_name` に使います。パイプラインの他の部分も、この手順書の実例も、これを観測点の正式な名称として扱います。

## 手順 2 — agency_id を調べる

次の参照専用のクエリを、実際の Postgres（`DATABASE_URL` が指す開発用データベース、または本番データベース）に対して自分で実行してください。自動化した手順としては実行しません。これは `SELECT` だけです。次の手順の書き込みは運用者自身の対象データベースに対して行い、エージェントが開発用データベースへ書き込むことはありません。

```sql
SELECT agency_id, agency_name FROM agencies WHERE agency_name ILIKE '%<name>%';
```

結果から `agency_id` を控えます。これは `agency_weather_stations` の主キーです。

## 手順 3 — 対応づけの行を挿入する

手順 1 の観測点 ID と名称、手順 2 の agency_id を使って、次を実行します。

```sql
INSERT INTO agency_weather_stations (agency_id, station_id, station_name, source, note)
VALUES (<agency_id>, '<station_id>', '<station_name>', 'jma_amedas', '<note>');
```

列についての注意です。

- `source` は `'jma_amedas'` にします。`pipeline/weather.py` が現在取り込む唯一の取得元です（そのモジュールの `WEATHER_SOURCE`）。列の既定値が `'jma_amedas'` なので、省略しても同じです。
- `note` は**公開**されます。`/weather_delay` は、ログインの有無に関わらずすべての呼び出し元へこれをそのまま返します。この観測点がなぜこの事業者の運行区域を代表するのか（地理、立地）を、運用者向けの文章で書いてください。契約条件、連絡先、職員名のような社内限定の内容は書かないでください。`NULL` のままにもできますが、何に対応づけた観測点なのかの説明がないと、読む人には信頼しにくくなります。
- `agency_id` は主キーなので、事業者ごとの代表観測点は同時に 1 つだけです。同じ市内で運行する事業者のように、複数の事業者が同じ `station_id` を指すことは想定どおりです。すでに行がある事業者の対応先を変えるときは、`INSERT` ではなく `UPDATE` を使います（`INSERT` は主キーの重複で失敗します）。

  ```sql
  UPDATE agency_weather_stations
  SET station_id = '<station_id>', station_name = '<station_name>', note = '<note>'
  WHERE agency_id = <agency_id>;
  ```

## 手順 4 — 取り込みのキルスイッチを有効にする

`WEATHER_INGEST_ENABLED`（`.env.example` と `docs/operations.md` に記載）は、全体で 1 つの真偽値で、既定は `false` です。`pipeline/weather.py` のすべての外部取得を制御し、事業者ごとの設定ではありません。対象の事業者が限られるのは、取り込みの処理が `agency_weather_stations` に行のある `station_id` の重複を除いたものだけを取得するためです（`pipeline/weather.py` の `_STATIONS_SQL`）。行のない事業者は、このスイッチに関わらず取得の対象になりません。

デプロイ環境の環境変数に設定します（ローカルや開発なら `.env`、本番なら本番環境の変数ストアなど）。

```
WEATHER_INGEST_ENABLED=true
```

新しい値を読み込むには、アプリのプロセスの再起動（または再デプロイ）が必要です。このスイッチは登録済みの機能フラグ（`weather_ingest_enabled`）でもあるため、管理者がフラグのページ（`/admin/flags`）から、再起動なしで有効にすることもできます。そこで設定した上書きは環境変数より優先されます。すでに上書きが無効になっている場合は、環境変数を設定して再起動しても、上書きを変更または解除するまで何も変わりません。フラグのページの「ソース」の列で、どちらが効いているかを確認できます。有効にすると、次のようになります。

- cron の経路（`api/routers/internal.py` の `_run_weather_ingest`）が、通常のスケジュールで登録済みの全観測点を自動的に取り込みます。処理時間は `CRON_INGEST_BUDGET_SEC` で上限が決まります。
- 運用者は `make ingest-weather`（任意で `DAYS=<n>`。`pipeline.weather.PUBLICATION_WINDOW_DAYS` が上限）で、すぐに過去分を取り込むこともできます。気象庁はその期間より古い観測値を公開しないため、それより大きい日数を指定してもエラーにならず、黙って上限に切り詰められます。`DATABASE_URL` が指すデータベースへ書き込むので、これは運用者の作業です。エージェントが実行するのは、使い捨ての組（`:5544/transit_test`）に対してだけです。

スイッチを再び無効にしても、どこでも問題なく何もしない動作になります。cron の経路も `make ingest-weather` もログを出して取り込みを飛ばし、`/weather_delay` は保存済みの行を読み続けます（履歴は削除されません）。

## 実例 — 青森市バス（実証運行の事業者）

1. **観測点の検索**: `amedastable.json` の `31312` には `"kjName": "青森"`、`"type": "A"`（降水量・気温・風・日照を観測）とあります。これは青森市の観測点で、青森市内で運行する事業者には適切な選択です。
2. **事業者の検索**: 運用者が、実際のデータベースに対して `SELECT agency_id, agency_name FROM agencies WHERE agency_name ILIKE '%青森市バス%';` を実行し、返された `agency_id` を控えます（以下では `<agency_id>` と書きます。このクエリの結果の実際の値に置き換えてください）。
3. **挿入**:

   ```sql
   INSERT INTO agency_weather_stations (agency_id, station_id, station_name, source, note)
   VALUES (
       <agency_id>,
       '31312',
       '青森',
       'jma_amedas',
       '青森市バスの運行区域は青森市街地に集中しており、青森地方気象台（AMeDAS 31312・青森）が最も近い代表観測点のため採用。'
   );
   ```

4. **取り込みの有効化**: `WEATHER_INGEST_ENABLED=true` を設定して再起動するか、再起動なしで `/admin/flags` から `weather_ingest_enabled` を有効にします（どちらが優先されるかは上の手順 4 のとおりです）。そのあと `make ingest-weather` を実行すると、直近の `PUBLICATION_WINDOW_DAYS` 日分をすぐに取り込めます。

## 動作の確認

すべて参照専用です。

- `SELECT * FROM weather_daily_observations WHERE station_id = '31312' ORDER BY obs_date DESC LIMIT 5;` で、次の cron 実行または `make ingest-weather` の後に行が増えていくはずです。
- `GET /api/{agency_id}/weather_delay` が `available: false` ではなく `available: true` を返すはずです（範囲内の運行日が 1 日でも観測値と対応づけば true になります）。雨の日と晴れの日の両方で十分な日数がたまるまで（`pipeline/reports/weather.py` の `MIN_DAYS_PER_GROUP`）、応答には `low_confidence: true` も付きます。取り込みを有効にした直後は想定どおりの状態で、何かが壊れているわけではありません。
- アプリケーションのログに、`weather: ingest disabled (source=...); skipping weather ingest` ではなく `weather: wrote N of M station-days examined`（`pipeline/weather.py` の `ingest_weather` が出す info レベルのログ）が出ます。後者の `source` は取り込みを止めている制御を示し、`override`（管理画面のフラグ）または `env (WEATHER_INGEST_ENABLED)` のどちらかです。

## 主要なファイル

| ファイル | 役割 |
|---|---|
| `db/migrations/0042_weather_observations.up.sql` | `agency_weather_stations` / `weather_daily_observations` のスキーマ |
| `pipeline/weather.py` | 取得と集計のロジック、`weather_ingest_enabled()` のキルスイッチ、`ingest_weather()` |
| `pipeline/reports/weather.py` | `/weather_delay` の雨天と晴天の比較を読む側 |
| `api/routers/reports.py` | `GET /weather_delay` のエンドポイント、`WeatherStation`/`WeatherDelayResponse` モデル |
| `api/routers/internal.py` | `_run_weather_ingest` — `ingest_weather` を呼ぶ cron の経路 |
| `gtfs_pipeline.py` | `cmd_ingest_weather` — `make ingest-weather` の裏にある `ingest_weather` CLI サブコマンド |
| `.env.example`, `docs/operations.md` | `WEATHER_INGEST_ENABLED` の説明 |
