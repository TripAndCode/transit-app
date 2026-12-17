# ライブの地図

[English](map-tab.md) | 日本語

ライブの地図は、各便が最後に報告した停留所と遅れ、そしてフィードが信頼できる程度に新しいかを示します。
1日の再生では、同じ地図の上で一つの運行日を再生します。傾向や比較は、ほかの画面が扱います。ライブの
データの経路、空の状態、レイヤーを変える前に読んでください。

MapLibre の約束事（遅延読み込み、スタイル変更後のレイヤーの付け直し、レイヤーの順番）は
`.claude/skills/maplibre-map/SKILL.md` にあります。このページでは繰り返しません。

## マーカーの意味

マーカーは「この便が最後に報告した停留所と遅れ」で、車両の位置ではありません。コレクターが取るのは
GTFS-Realtime の `TripUpdate` で、GPS ではないからです。API は便ごとに、最新の取得から最も近い停留所の
更新を選び、静的な停留所の座標に置きます。

1. リアルタイムの `stop_id` を `static_stops` と照合します。
2. フィードに `stop_id` がなければ、`static_stop_times` の `(trip_id, stop_sequence)` から求めます。
3. `static_stops` から `stop_lat` と `stop_lon` を読みます。

停留所を求められない便は、件数には入りますが、地図には描きません。画面は地図の下でそのことを伝えます。

選んだ便については、`/delays/live-progress` が直近 6 時間の取得ごとに同じ規則を当て、停車順ごとに最新の
報告を残します。その軌跡は報告された進み方で、停留所を通過したことを確かめたものではありません。

## 経路と条件

- `/agencies/:agencyId/live` が唯一のマウント先です。同じ事業者の `operations`、`overview`、`map` は、
  クエリ文字列を保ったままここへリダイレクトします。コンポーネントは一度だけマウントするので、これらの
  URL を行き来しても MapLibre の GL コンテキストは残ります。
- 開いたとき、カメラは事業者の停留所の範囲を映します（`GET /api/{agency_id}/stops/bounds`、
  `cameraChoreography.ts` の `revealAgency`）。事業者ごとに一度だけです。報告している便がなくても
  映すので、静かな夜でも事業者の路線網から始まります。
- ライブが使う条件は `routes`、`late`、`early` だけです（`LIVE_SCOPE_APPLIED`）。ほかの画面から
  持ち越した条件は灰色で示し、それを使う画面のために値を保ちます。
- 系統を変えると、選んでいた系統、方面、便を、同じ URL の書き込みで外します（`liveScope.ts`）。
- タイルは、各便の最新の報告を条件の定時の幅で数えます。そのため「遅れ」は固定の 5 分ではなく `late`
  に従います。早い側の端より早い便はどちらにも数えず、その数を注記で示します。CSV には、タイルが数えた
  便だけが入ります。
- 「確認したい便」の行は、`routeHref` で系統のページへリンクします。ライブから過去の分析へ移る、
  唯一のリンクです。

## フィードの状態と空の地図

`FeedStatus.tsx` は、フィードについて画面が示す唯一の状態です。最後の報告、今日の始発と最終の到着、
「今すぐ更新」を並べます。この画面では、シェルの鮮度のチップはライブの読みを出さず、地図の上にも何も
重ねません。

報告している便がないとき、`emptyMapReason.ts` が理由を伝えます。読み込んだ時刻表による今日の運行時間
（`GET /api/{agency_id}/today/service-hours`）を使います。

- **終わった、まだ始まっていない。** 最終の到着のあとは、運行が終わったと伝えます。始発の前は、始発の
  時刻を示します。どちらも、フィードがその前の運行のあいだに最後の報告をしていたときだけ伝えます。
- **止まっている。** 運行時間中にライブの時間幅より長くフィードが静かなら、いつから静かかを伝えます。
  静かな時間は、早くても始発から数えます。
- **絞り込み。** フィードがまだ報告しているなら、系統の絞り込みで描く便がなくなったということです。
- **運行時間がない。** その日に時刻表の便がない、または運行時間を読めないときは、固定の夜間の休止
  （00:00〜05:00 JST）で代えます。

「観測便」「N を超える遅れ」「定時率」のタイルは、報告している便があるあいだだけ出します。空のフィードを、
ダッシュや 0 で表すことはありません。

## 更新

クライアントは、ライブの便と選んだ便の進み方を 30 秒ごとに、運行時間を 5 分ごとに取り直します。

「今すぐ更新」は `POST /api/{agency_id}/delays/refresh` を送り、`updates_live` に書き込みます。

- ローカル開発の SSH の経路があれば、コレクターの最新の protobuf を取ります。なければ、事業者のライブの
  フィードの URL を取得します。
- ログインしていなくても使えます。呼び出し元（アドレス、ログイン中はアカウント）ごとに 1 分 5 回までです。
- 最後に成功した取得から `LIVE_POLL_COOLDOWN_S`（30 秒）以内なら、取得せずに `{"status": "recent"}`
  を返します。
- 取り込みのアドバイザリロックが、重なる取得を 409 で拒みます。

## レイヤーと背景地図

地図の下のバー（`MapBar.tsx`）は、マーカーの凡例と操作を持ちます。操作は「全便を画面に収める」
「1日の動きを再生」、過去の日をバスタウンで再生するリンク、「レイヤー」です。レイヤーのパネル
（`MapStyleControl.tsx`）は、地図の上へ向かって開きます。

- **背景地図：** `osm`、`pale`、`std`、`photo` です（`frontend/src/styles/mapStyle.ts`）。既定は `pale`
  です（`DEFAULT_MAP_STYLE_ID`）。URL の `style` が localStorage の `transit.mapStyle` より優先します。
- **暗さ：** 背景地図の暗さのスライダーで、`transit.mapDim` に保存します。
- **起伏：** 停留所ごとの柱で、高さは平均遅延です。既定では切ってあり、地図を `RELIEF_PITCH` まで
  傾けます。URL の `relief` が `transit.mapRelief` より優先します。
- **区間の光**（`transit.mapPearl`）と**環境光**（`transit.mapLight`）は、既定で入っています。動きを
  減らす設定のもとでは、チップの状態にかかわらず、どちらも切ります。
- `VITE_MAP_STYLE_URL` は背景地図の一覧を置き換え、レイヤーの操作を隠します。

## 1日の再生

「1日の動きを再生」は、地図を一つの運行日の再生に切り替え、1 時間ずつ進めます。

- `useDayPlayback` は、再生を始めたときに `GET /api/{agency_id}/delays/timeline` を取得します。再生位置は
  経過した実時間から決めるので、タイマーが遅れても再生がずれていくことはありません。
- `date` がなければ、エンドポイントは最後に観測した運行日を使います。フレームは 05:00〜24:00 を
  60 分ごとに区切ります。停留所を描くには、区切りの中で `MIN_BUCKET_SAMPLES` 件の観測が要ります。
  1 フレームの点は `MAX_POINTS_PER_FRAME` までです（`pipeline/reports/timeline.py`）。
- `useTimelineLayers` は、再生中はライブのレイヤーを隠します。いまのフレームとその前の二つを、薄れていく
  軌跡として描きます（`GHOST_OPACITY`）。
- 再生は一日の終わりで最初に戻ります。動きを減らす設定のもとでは、一つずつ進めるボタンを出し、自動では
  再生しません。

## データの経路

| フロントエンドのフック | エンドポイント | 役割 |
|---|---|---|
| `useLiveTrips` | `GET /api/{agency_id}/delays/live` | 便ごとの最新の報告一つ。停留所の座標と行き先付き |
| `useLiveTripProgress` | `GET /api/{agency_id}/delays/live-progress?trip_id=...` | 一つの便の報告された停留所 |
| `useTodayRouteSummary` | `GET /api/{agency_id}/today/route-summary` | 同じ曜日区分の基準と比べた、系統ごとの今日の値 |
| `useServiceHours` | `GET /api/{agency_id}/today/service-hours` | 今日の始発と最終の到着 |
| `useRouteShape` | `GET /api/{agency_id}/route-shape` | 選んだ系統の形状 |
| `useTimeline` | `GET /api/{agency_id}/delays/timeline` | 再生のための、一つの運行日の遅延のフレーム |

- **`/delays/live`** は、事業者の最新の保存済みの観測から遡って 5 分間を読みます。便ごとに 1 行で、
  最大 500 行です。時間幅が相対的なので、遅れて届くフィードでも表示されます。そのため UI は各報告の経過
  時間を示し、件数を「観測便」と表します。
- **`/today/route-summary`** は、進行中の運行日を読みます。運行日は `SERVICE_DAY_CUTOVER_HOURS`
  （04:00 JST）で切り替わるので、深夜の便は前の日に入ります。基準は、その系統の、今日と同じ時刻表の
  区分の締まった日で、期間は `TODAY_BASELINE_LOOKBACK_DAYS` です。区分は
  `pipeline.day_types.load_day_types` から取ります。そうした日が `MIN_SAME_CLASS_BASELINE_DAYS` 未満の
  系統は、すべての日に戻ります。どちらを使ったかは、レスポンスに出ません。基準は、事業者ごとに 5 分に
  一度まで読みます。
- **`/today/service-hours`** は `{date, hours}` を返します。`hours` は UTC の時刻か null です。
  `pipeline/service_hours.py` は、計画便数と同じ `running` の規則（`pipeline.planned_trips.plan_ctes`）
  で、時刻表だけから読みます。深夜 0 時を過ぎた時刻は、前の晩に入ります。結果は事業者と日ごとに 5 分間
  キャッシュし、時刻表を読み込むと消します。クライアントは、レスポンスが自分の運行日を示すときだけ使います。
- **ClickHouse の二つのテーブル。** `updates_live` は、いまの運行日とその前の日、それより後の日を持ちます。
  `updates` は、それより古い日と、アーカイブの取り込みが書いたものを持ちます。今日と過去のどちらも
  問われうるエンドポイントは、`updates` と決め打ちせず、`api.clickhouse.table_holding`
  （`pipeline.clickhouse.live_table_for` の上に作ったもの）でテーブルを選びます。

## コードの場所

- `frontend/src/tabs/MapTab.tsx`：作業画面、MapLibre のライフサイクル、レイヤーの設定。
- `frontend/src/tabs/map/`：フィードの状態、空の地図の理由、マーカー、条件の書き込み、再生。
- `frontend/src/styles/mapStyle.ts`：背景地図の一覧と、保存した選択。
- `api/routers/map.py`：ライブの便、進み方、更新、今日のまとめ、タイムラインの経路。
- `pipeline/reports/timeline.py` と `pipeline/service_hours.py`：再生のフレームと今日の運行時間。
