# 停留所（全事業者）

[English](places.md) | 日本語

想定する利用者の用事: 1 つの停留所を、乗客と同じように、そこに停まる全事業者をまたいで見ること。場所（place）は、1 地点にある全事業者の停留所で、各事業者の `stop_id` や表記の違いは問いません。結び付けの規則を含む定義は、算出方法の[事業者をまたぐ停留所（場所）](../methodology.md#事業者をまたぐ停留所場所)にあります。このページでは、場所の作成、提供、表示と、要モニタリング地点一覧を説明します。

## テーブルと再構築

`stop_places`、`stop_place_members (place_id, agency_id, stop_id)`、`stop_place_builds` は、`pipeline/stop_places.py` が `static_stops` と `agencies.deleted_at` だけから作ります。外部キーはありません。`linked` が停留所の組ごとに判定し、`build_places` が連結成分を取ります。

- **漏れなし。** 位置のあるすべての有効な事業者の停留所に、メンバー行がちょうど 1 つあります。
- **LEFT JOIN。** 読む側は `static_stops` を LEFT JOIN します。前回の再構築のあとで削除された停留所は `in_timetable: false` になります。
- **安定した ID。** `place_id` は、場所の最小のメンバー（`agency_id`、次に `stop_id`、コードポイント順）の SHA-256 の先頭 16 桁です。
- `name_en` は NULL です。英語の停留所名を読み込んでいないからです。
- **再構築。** `analyze` がコミットのあとに `stop_places.refresh` を呼びます。停留所と、モジュールのソースや設定のダイジェストで、書き込むかどうかを決めます。失敗しても analyze は失敗させません。`gtfs_pipeline.py rebuild_places [--force]` は、すぐに再構築します。

## API

どれも公開で、事業者の範囲の外です（`api/routers/places.py`）。

- `GET /api/places?q=` は、文字列に合う場所を最大 20 件、事業者の多い順に返します。`truncated` は、まだあることを示します。
- `GET /api/places/of-stop?agency_id=&stop_id=` は、停留所の場所を返し、なければ 404 です。
- `GET /api/places/{place_id}?date=&day_type=&from=&to=`（`pipeline/reports/places.py` の `read_place`）は `operators` を返します。各事業者に、1 時間ごとの計画出発（`date` に有効な版の、`day_type` の代表日）と、`from`〜`to` の実績の値を付け、それぞれ個別に判定と刻印をします。`combined` は、読める事業者の 1 時間ごとの計画出発を足した値、平均間隔、`longest_gap_min` です（出発時刻が読めない事業者が `gaps_unread` にあれば null）。`members` は停留所の一覧です。実績の値は合算しません。
- `GET /api/places/{place_id}/annotations?from=&to=`（[annotations.ja.md](annotations.ja.md)）は `api/routers/scope_annotations.py` にあります。

すべての事業者に 2 つの約束があります。どの日も計画を読めないときは、`delivered_missing: "unreadable"` を返し、計画便数は 0 でなく出しません。自身のデータで比較可能性の確認が通らないときは、値を出しません（`shown: false` と `reason`、`figures_shown`）。予測値の確認は、ここで順位を付けないので、何も隠しません。

## 画面

`/places` と `/places/:placeId` は、事業者のルートの外にある遅延読み込みのページで、サイドバーから開きます。

- **検索**は、複数の事業者が停まる場所を先に並べます。
- **範囲。** 「日」のチップで `day_type`（平日、土曜、日曜・祝日）を選びます。
- **実績の値**は期間のすべての日が対象です。値を出さない事業者には、ダッシュと理由を出します。
- その場所に点がある**路線軸**にリンクします（[corridors.ja.md](corridors.ja.md)）。

## 要モニタリング地点

`GET /api/network/supply/monitoring` は、ある時間帯の計画出発が足りない場所を `json`、`csv`、`xlsx` で返します（`pipeline/reports/monitoring.py`）。クエリは `date`、`day_type`、`from_hour`、`to_hour`、`max_gap_min`、`min_departures`、`compare`、`format`、`lang` です。定義は算出方法の[要モニタリング地点一覧](../methodology.md#要モニタリング地点一覧)にあります。供給の地図からダウンロードできます。

- **1 日 1 回の読み取り。** `read_supply_day` は、時間帯や基準が違っても、メンバーの停留所の時間別の値を 1 回で読みます。
- **合わせた空き。** 時間帯の端と時間をまたぐ空きは正確です。1 つの停留所だけが出る時間、またはどの停留所も 2 本以下の時間の中の空きも正確です。それ以外は 1 時間未満という上限しか分かりません。そのため `max_gap_min` は 60 以上（`MIN_GAP_THRESHOLD_MIN`）で、特定できない空きは `null` です。
- **除外した事業者**は `excluded` に挙げます。読める事業者だけで載る場所は `unknown` になります。
- **範囲。** `max_gap_min` は 60 から時間帯の長さ未満まで、`min_departures` は 0（無効）から 12 まで、既定は 2 です。
- **レイアウト。** `pipeline/reports/monitoring_layout.py` が、アプリ独自の列を持ちます。省庁が列の形式を定めていないからです。`kotsu_kuhaku_monitoring` のようなプリセットは、独自の列を使います（[office-exports.ja.md](office-exports.ja.md)）。

## コードの場所

`pipeline/stop_places.py`、`pipeline/reports/places.py`、`pipeline/reports/monitoring.py`、`api/routers/places.py`、`frontend/src/pages/places/`。
