# 注記

[English](annotations.md) | 日本語

想定する読者の用事（[audience.md](audience.ja.md)）：Time の日別の推移グラフに急な変動があれば、考えられる原因がグラフの
そばに出ます。祝日、ダイヤ改正、大雨、フィードの欠け、事業者の運行情報、管理者のメモです。

## 種類

1 つのエンドポイントが、すべての種類を開始日、次に種類の順で返します。自動の種類は要求のたびに計算するので
（`pipeline/reports/annotations.py`）、作り直しは要りません。

- `note`：管理者が入力した出来事。画面では「メモ」。事業者全体か 1 つの系統に付けます（`annotations`）。
- `service_alert`：事業者が配信した GTFS-RT のサービスアラート。画面では「運行情報」（`service_alerts`）。
- `holiday`：日本の祝日。日本語の名前で示します（`jpholiday`）。
- `timetable_version`：新しい時刻表の版が有効になる最初の日（`agg_schedule_revision_daily`）。
- `weather_extreme`：日降水量が `HEAVY_RAIN_PRECIP_MM`（20 mm）以上の日（`weather_daily_observations`）。
- `feed_outage`：アーカイブから取った日のうち、観測数が同じ曜日区分の通常の日の `FEED_GAP_SHARE`（半分）に届かない日
  （`agg_daily_trend`、`agg_feed_health`）。
- `live_sampled_day`：観測の大半が、収集基盤のアーカイブではなくライブの経路から来た日（`agg_feed_health`）。

- 系統に付けられるのはメモとアラートだけで、その系統を求めたときだけ返ります。
- 雨は、観測所の日合計です。気象庁 AMeDAS の観測値から集計します。ちょうど 20 mm の日は、ここでは印を付けますが、
  雨と遅れの比較では `5-20mm` に数えます。雪には印を付けません。観測のない日にも付けません。
- `feed_outage` は、範囲とその前の `FEED_GAP_PEER_DAYS`（28）日のうち、同じ曜日区分の日の中央値と比べて判定します。
  比べる日が `FEED_GAP_MIN_PEERS`（3）日以上あるときだけ判定します。ライブで取った日は、判定の対象にも比べる日にもしません。

## API

`GET /api/{agency_id}/annotations?from=&to=[&route=CODE]`（`api/routers/annotations.py`）。公開で、レート制限があります。
レポートが認める幅を超える範囲は、開始側を切り詰めます。`from` が `to` より後なら 422 です。

- 返すもの：`annotations`、`from_date`、`to_date`、`thresholds`（グラフが規則を示せるように）、`weather_attribution`
  （`Accept-Language` に従う）、`failed_kinds`。
- 各注記は、`kind`、`start_date`、`end_date`（含む）、`scope`（`agency` か `route`）、`scope_id`、`title`、`body`、
  `value`（雨量 mm、または通常の日に対する観測数の割合）、`id`（メモだけ。書いた人は返しません）、`cause` と `effect`
  （アラートの列挙名。ほかは null）を持ちます。
- 読めなかった種類は、ログに残し、`failed_kinds` に挙げて、結果から外します。

## 手入力の注記

メモには、範囲（`agency`、または `route` で `scope_id` に路線コード）、開始日と終了日、`title`（1〜120 文字）、`body`
（2,000 文字まで）があり、CHECK 制約で守っています。管理者は `/api/admin/annotations` から書きます
（[admin-control-room.md](admin-control-room.ja.md#注記)）。読者はログインしないので、メモは誰が読んでもよい文章で、
内部向けの内容は書きません。

## サービスアラート

事業者の `alerts_url`（管理者が設定します。既定は空）のフィードを `service_alerts` に取り込みます
（`pipeline/service_alerts.py`）。

- **取得：** 単独ポーラーが、自分のスレッドで `ALERTS_INTERVAL_SEC`（5 分）ごとに各フィードを読みます。全事業者の取り込み
  と `gtfs_pipeline.py ingest_alerts` は 1 回だけ読みます。取得は `pipeline.url_guard.safe_urlopen` を通します。
  FeedMessage でない本文は取得の失敗で、何も変えません。
- **範囲：** 系統か便を挙げるアラートは系統に付けます。便は読み込んだ時刻表で系統に引きます。引けない便は、系統は付いた
  まま系統なしになり、どこにも表示せず、事業者全体には広げません。事業者だけ、路線種別、停留所だけを挙げるアラートや、
  `MAX_ROUTE_CODES` を超える系統を挙げるアラートは、事業者全体に付きます。文は日本語、なければ英語を取ります。
- **同一性：** `alert_key` は、エンティティ ID ではなく、文、cause、effect、期間、対象の系統と便の要約値です。フィードに
  よっては、取得のたびに同じアラートを新しい ID で出し直すからです。編集されたアラートは新しい行です。見つけるたびに
  `last_seen` を進め、その日を `seen_days` に足し、系統を合わせます。行は削除しません。
- **終了：** 完全なポーリングで出てこなかったアラートは終了とします（`gone_at`）。あとで見つかれば解除します。空の
  フィードも完全なポーリングです。取得の失敗や、`MAX_ALERTS` で打ち切ったポーリングでは、何も終了にしません。
- **上限：** 文は信頼できず、公開されます。NFC のプレーンテキストで保存し、見出しは 200 文字、説明は 2,000 文字で切り、
  React のテキストとして表示します。マークアップにはしません。フィードごとのアラート、期間、系統の数にも上限があります
  （`MAX_ALERTS`、`MAX_PERIODS`、`MAX_ROUTE_CODES`）。
- **期間**（`alert_spans`、範囲で切り詰め）：期間のないアラートは、ポーリングが連続して見つけた日の連なりごとに 1 つの印です。
  期間のあるアラートは、日本の暦の時刻で、終わりを含めずに描きます。0 時から 0 時までの期間は 1 日です。終了したら、
  `gone_at` の日より先には伸ばしません。同じ印は 1 つにまとめます。

## グラフ

`frontend/src/components/charts/DailyChart.tsx` が、Time の日別の推移に印を描きます。系統がちょうど 1 つなら、その系統の
メモとアラートも求めます。

- `timetable_version` は、高さいっぱいの点線で、「ダイヤ改正」と表示します。ほかの種類は、グラフの下の専用の段に短い
  棒で描きます。メモはアクセントの色、ほかは 3 番目の文字色です。警告の赤は使いません。
- 点のない日の印は描きません。
- ツールチップは、その日の注記を、説明になりやすい順に並べます。アラートは、説明の先頭 120 文字と、原因と影響を言葉で示します。
- 種類ごとのチェックボックスで隠せます（`localStorage` の `transit.annotationKindsHidden`）。
- 読み込みに失敗したときは、欠けた印を静かな一文で示します。
- 管理者が日をクリックするか、その日で Enter か Space を押すと、その日のメモを編集、削除、追加できます。

## 異常な日に名前を付ける

推移の最も遅い日の下と、Pulse の最新日の注に、`explainingAnnotations`
（`frontend/src/components/charts/chartAnnotations.ts`）が、その日に重なる注記を最大 2 つ名前で示します。順序は、
事業者より系統、重なる日数が多い、期間が狭い、種類の順（`note`、`service_alert`、`timetable_version`、`holiday`、
`weather_extreme`、`feed_outage`、`live_sampled_day`）、開始日です。3 つ以上あるときは、説明せず暦を並べます。

- Pulse は `feed_outage` を使いません。日を、十分に観測できたと判定したあとでしか順位を付けないからです。
- アラートは見出しで示します。見出しがないとき、または cause も effect も示さないとき（`UNKNOWN_*`/`OTHER_*`）は、
  説明の先頭 60 文字で示します。

## レポートの CSV

レポートの CSV（`GET /api/{agency_id}/reports/{report_type}?format=csv`）は、冒頭の注に期間の注記を並べます。出典の
表示の前です（`_csv_annotation_rows`、`api/routers/reports.py`）。

- 先頭の行に件数を書き、数値がこれらの日を除いても補正してもいないと述べます。曜日、時間帯、サービス、停留所、方向を
  絞ったときは、注記が日付だけで選ばれていることも書きます。
- 行は日付順で、ツールチップと同じ文言を日本語で、日付は ISO 形式で書きます（`pipeline/query/formatter.py` の
  `format_annotation_footnotes`）。続けて、種類ごとの規則、気象の出典、失敗した種類を書きます。
- `ANNOTATION_ROWS_MAX`（50）行を超えると、メモとアラートを残し、残りは 1 行にまとめて種類ごとに数えます。
- 遅い区間（`.../segments/slow-zones?format=csv`）は、読む 8 週間の事業者の注記を載せ、系統のものは載せません。乗継ぎペアの
  信頼性の CSV は、事業者ごとに 1 ブロックです。ほかの CSV にはありません。

## 停留所と路線軸で

停留所（`/places/:placeId`）と路線軸（`/corridors/:id`）の画面は、数値の下に期間の注記を並べます。
`GET /api/places/{place_id}/annotations` と `GET /api/corridors/{id}/annotations`（`api/routers/scope_annotations.py`）は
公開で、範囲は事業者のエンドポイントと同じく切り詰めます。不明な場所や路線軸は 404 です。

- そこに停留所を持つ稼働中の事業者を 1 回ずつ読み（`pipeline/reports/place_annotations.py`）、その停留所に停まる系統の
  系統つきの印を足します（`agg_stop_routes`、全期間。多めに含め、漏らしません）。祝日は 1 回だけ足します。
- 事業者だけが違う印は 1 つにまとめ、`agency_ids` を並べ替えて持ちます。
- 応答には `agencies` と `failed`（`{agency_id, kind}`）を足します。読めなかったものは失敗にならず、挙げます。

作っていないもの：場所や路線軸に付けるメモ、停留所を挙げるアラート、公開イベントの取り込み。
