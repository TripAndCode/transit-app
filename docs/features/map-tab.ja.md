# ライブの地図

[English](map-tab.md) | 日本語

今日何が走っているか、1日のうちに遅れがどう動くかを知りたい読者のための画面です。各便が最後に報告した停留所と遅れ、フィードが信頼できるほど新しいかを示します。1日の再生は、1つのサービス日を同じ地図で再現します。MapLibre の約束事は `.claude/skills/maplibre-map/SKILL.md` にあります。

## マーカーの意味

マーカーは「この便が最後に報告した停留所と遅れ」で、車両の位置ではありません。収集するのは GPS ではなく、GTFS-Realtime の `TripUpdate` です。API は、各便の最新のポーリングから最も近い停留所の更新を取り、静的な停留所の座標に置きます。`stop_id` がないときは `(trip_id, stop_sequence)` から求めます。停留所を特定できない便は、件数には数えますが描かず、画面がそう伝えます。`/delays/live-progress` は、選んだ便が過去6時間に報告した進行を返します。停留所を通過した確認ではありません。

## 条件

- `/agencies/:agencyId/live` が唯一の表示先で、`operations`、`overview`、`map` はここへ転送します。
- ライブが使うのは `routes`、`late`、`early` だけです（`LIVE_SCOPE_APPLIED`）。ほかの条件は灰色になります。系統を変えると、選んでいた系統、方向、便を外します。
- タイルは、各便の最新の報告を、スコープの定時の範囲で数えます。早発の端より早い便はどちらにも数えず、注記に件数を示します。CSV には、タイルが数えた便が入ります。
- 「確認が必要な便」は系統のページへリンクします。ライブから過去の画面への唯一の直接のリンクです。

## フィードの状態と空の地図

`FeedStatus.tsx` が、フィードについて語る唯一の場所です。最後の報告、今日の始発と終着、**今すぐ更新**を示します。報告中の便がないときは、`emptyMapReason.ts` が、今日の運行時間（`GET /api/{agency_id}/today/service-hours`）から理由を示します。運行が終わった、またはまだ始まっていない、運行時間中にフィードが止まっている、系統の絞り込みで何も残らない、のいずれかです。運行時間が分からないときは、固定の夜間の休み（日本時間の0:00〜5:00）を使います。「観測」「N 分超の遅れ」「定時率」のタイルは、報告中の便があるときだけ出します。空のフィードを、ダッシュやゼロで表すことはありません。

クライアントは便を30秒ごとに取り直します。**今すぐ更新**は `POST /api/{agency_id}/delays/refresh` を送り、事業者のライブのフィードを `updates_live` へポーリングします。サインインなしで使え、1人あたり1分に5回までです。前回のポーリングから `LIVE_POLL_COOLDOWN_S`（30秒）以内なら `{"status": "recent"}` を返し、重なったポーリングには409を返します。

## レイヤーと1日の再生

地図の下のバーに、**全便を画面に収める**、**1日の動きを再生**、**レイヤー**があります。背景地図は `osm`、`pale`（既定）、`std`、`photo` です（`frontend/src/styles/mapStyle.ts`）。レイヤーには暗さのスライダーと、停留所ごとの柱で平均遅延を高さにするレリーフもあります。`VITE_MAP_STYLE_URL` で一覧を差し替えると、レイヤーは隠れます。区間の強調と環境光は、動きの軽減設定ではオフになります。

**1日の動きを再生**は、最新の観測日（または `date`）を `GET /api/{agency_id}/delays/timeline` から再生します。5:00〜24:00を60分ごとのフレームにし、停留所は `MIN_BUCKET_SAMPLES` 件の観測があるときだけ描きます（`pipeline/reports/timeline.py`）。動きの軽減設定では、ステップのボタンを出し、自動再生はしません。

## データの経路

| エンドポイント | 目的 |
|---|---|
| `GET /api/{agency_id}/delays/live` | 便ごとの最新の報告1件と、停留所の座標 |
| `GET /api/{agency_id}/delays/live-progress?trip_id=...` | 1便が報告した停留所 |
| `GET /api/{agency_id}/today/route-summary` | 系統ごとの今日の数値と、同じ日種別の基準 |
| `GET /api/{agency_id}/today/service-hours` | 今日の始発と終着 |
| `GET /api/{agency_id}/route-shape` | 選んだ系統の形状 |

- `/delays/live` は、事業者の最新の観測の5分前から読み、最大500便です。窓は相対なので、遅れたフィードでも表示でき、画面は報告ごとの経過時間を示します。
- `/today/route-summary` は進行中のサービス日（日本時間4:00で切り替わる）を読みます。基準は、今日と同じ時刻表の区分の、終わった日です（`pipeline.day_types`）。`MIN_SAME_CLASS_BASELINE_DAYS` に満たなければ全日に戻ります。今日はライブで `updates_live` から計算し、基準は `agg_route_daily_dist` から取ります。
- `updates_live` は現在のサービス日、その前日、それ以降の日を持ち、`updates` はそれより古い日を持ちます。表は `api.clickhouse.table_holding` で決め、`updates` を直接は指しません。

コード：`frontend/src/tabs/MapTab.tsx`、`frontend/src/tabs/map/`、`api/routers/map.py`、`pipeline/service_hours.py`。
