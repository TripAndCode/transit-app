# 路線軸

[English](corridors.md) | 日本語

想定する利用者の用事: 1 本の通りや線を、そこを走る全事業者をまたいで、乗客と同じように読むこと。路線軸は、管理者が名前を付けた、順に並ぶ場所（[places.ja.md](places.ja.md)）の並びです。たとえば 広島駅 → 紙屋町 です。画面は、どの事業者の範囲にも属しません。どの便を数えるか、各数値が何を意味するかは、算出方法の[路線軸](../methodology.md#路線軸)で定義しています。このページでは、保存、読み取り、API を説明します。

## 保存

`corridors` と `corridor_points (corridor_id, position, agency_id, stop_id)` に入ります。管理者が `api/routers/admin_corridors.py` から書き込みます（[admin-control-room.ja.md](admin-control-room.ja.md#路線軸)）。再構築はしません。

- **点は場所の ID より長く残ります。** 場所の再構築で場所の ID が動くことがあるため、`corridor_points` は、書き込み時に各場所が持っていた停留所をすべて残します。読むときは、各位置の場所を、いまその停留所を最も多く持つ場所とします（`RESOLVED_SQL`。同数なら ID が小さい方）。
- **点の状態。** どの停留所も場所に属さない点は `unresolved` です。前の隣の点と同じ場所になった点は `merged`、隣でない先の点がすでに持つ場所の点は `repeated` です。`unresolved` と `repeated` の点で、路線軸はそこで途切れます。
- **書き込み。** 路線軸は 2〜30 か所です（`MAX_POINTS`）。書き込みは `place_ids` を 1 回の `INSERT … SELECT` で点にします。停留所のない場所は 422 で断ります。

## 便と数値

- **対象の便。** `trip_on_corridor` が便ごとに判定します。隣り合う点に `MIN_CONSECUTIVE_PLACES`（2）か所続けて停まる便が、どちら向きでも路線軸の便です。停まらずに通った点で、連なりは切れます。終点の停車や時刻のない停車も含め、すべての停車を読みます。
- **取得元。** 各事業者の有効な版、代表日、読めるかどうかは `stop_supply.agency_statuses` から取ります。便は保存した時刻表の停車時刻（`_TRIP_CALLS_SQL`）から取ります。
- **読めない事業者**は状態とともに載せ、合算には入れません。0 とは数えません（`not_read`）。読めない事業者しかない区間は `departures: null` です。
- **場所での実績。** 事業者ごとに、場所の画面と同じ値を出します（`places.observed_at`）。その場所のすべての出発が対象です。`observed[].operators[].serving` は路線軸の系統だけを、系統コードで突き合わせた値です。便ではなく系統を数えるので、場所の値を上回ることがあります。定時の件数がない日は両辺から外します（`uncounted_days`）。事業者や場所をまたいで合算しません。
- **便ごとの定時**（`corridor_trips.read_corridor_trips`）。路線軸に沿う便について、事業者ごとに 1 つの値を出し、1 便の 1 日を 1 と数えます。時刻表と対応づいた `trip_departures` が要り、それは `static_join` だけです。ほかの方式は `unmatched` です。定時は `-60 <= dep_delay <= 300` です。値は場所の値と同じ判定を、便の日数を標本数として通し、どの日の計画も読めないときは出しません。状態は `ok`、`unmatched`、`no_timetable`、`read_failed` で、どれも 0 とは読みません。
- **場所の間の走行時間**（`corridor_segments.read_corridor_segments`）。区間と方向ごとに、遅い区間の窓（`slow_zones.week_window`）の `agg_route_segment_runtime` から読みます。読むのは直接の停留所の組だけです。組ごとの走行は 1 本につなげず、中央値の和は中央値ではないからです。2 つの場所の間に停まる便は、その区間の値になりません。走行が `MIN_WEEK_SAMPLES` 未満の区間は `too_few_runs` です。ほかに `no_direct_pair`、`no_observed_runs`、`no_runs_newest_week`、`unavailable` が、値がない理由を示します。事業者は合算も順位付けもしません。

## API

どれも公開で、事業者の範囲の外です（`api/routers/corridors.py`）。

- `GET /api/corridors?place_id=`: 有効な路線軸を名前順に。`place_id` があれば、その場所に点がある路線軸だけです。
- `GET /api/corridors/{id}?date=&day_type=&from=&to=`: 点、時間帯と事業者ごとの便、区間ごとの合わせた出発、実績の値、定義の刻印。
- `GET /api/corridors/{id}/annotations?from=&to=`（[annotations.ja.md](annotations.ja.md)）。
- `GET /api/corridors/{id}/trips?from=&to=`: 便ごとの値。
- `GET /api/corridors/{id}/slow-segments?time_band=&day_type=`: 場所の間の走行時間。

`/corridors` と `/corridors/:corridorId` は、事業者のルートの外にある遅延読み込みのページです。サイドバーと場所の画面から開きます。

## 協議会向け報告

協議会レポート（[reports-tab.ja.md](reports-tab.ja.md)）は、`council_corridors` から `corridors` 節を載せます。画面と同じ読み取りで作ります。

- **対象の路線軸。** 有効なものを名前順に。順位は付けません。その事業者が、隣り合う組の両端に停留所を持ち、そこに沿って便が走るか、時刻表が読めないことが条件です。`broken` の路線軸は、その事業者がまだどれかの場所に停留所を持つ間は載せます。
- **計画便数。** 期間の最終日に有効な各事業者の版を、平日、土曜、日曜・祝日の代表日で読みます。関係する事業者の計画が読めないとき、または路線軸を走る事業者がいないときは、`own_share_pct` は null です。
- **実績の値。** その事業者自身のものだけです。ほかの事業者は `others` に名前を挙げます。
- **失敗。** 読み取りが失敗すると `corridors: null` になり、「読めませんでした」と示します。「なし」とは言いません。

## コードの場所

- `pipeline/reports/corridors.py`、`corridor_trips.py`、`corridor_segments.py`。
- `api/routers/corridors.py`、`api/routers/admin_corridors.py`。
- `frontend/src/pages/corridors/`。
- `tests/api/test_corridor_hiroshima.py` は、同梱のフィクスチャから 広島駅〜紙屋町 の路線軸を作ります。

まだないもの: 2 つの場所の間に停まる便がある区間の走行時間、失った分数による区間の順位付け。
