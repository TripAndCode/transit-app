# 路線分析タブ

[English](route-analysis-tab.md) | 日本語

1つの系統を選び、その系統のどこで遅れが積み上がるかを知りたい読者のための画面です。ページは `/agencies/:agencyId/routes/:routeCode`（`frontend/src/tabs/RouteDossier.tsx`、遅延読み込み）で、`routeHref`（`frontend/src/routes/destinations.ts`）から開きます。

## 画面に表示するもの

- **系統はページであり、絞り込みではありません。** パスの系統は `ScopeRouteContext` で画面に届くので、ページを開いても `routes` の条件は書き込みません。スコープバーで別の系統を1つ選ぶと、その系統のページへ移ります。複数選ぶと、路線の一覧を開きます。
- **スコープバー。** 共通のバーです（[analysis-tab.ja.md](analysis-tab.ja.md#スコープバー)）。系統の項目に変更の印は付かず、リセットでも変わりません。メニューの最後に「マイ系統にピン留め」があります。
- **要約カード**（`RouteSummaryStrip`）。事業者の中での位置を一文で示し、続けて5つの数値を示します。順位つきの平均遅延、定時率、5分超の割合、中央値と90パーセンタイル、観測数です。事業者全体の `ranking`、`on_time`、`worst_5min` のレポートから取るので、下限と除外は路線の一覧と一致します。最初の3つには、過去90日と中立のチップを付けます（[analysis-tab.ja.md](analysis-tab.ja.md) の「路線の表」▸「過去の基準」）。
- **経路の選択**（`RouteVariantPicker`）。観測した GTFS の形状を並べます（`?variant=<shape_id>`）。`direction_id` は任意で、空のことが多いためです。
- **前の期間と比べる**（`?compare=1`）。`from` の前日で終わる同じ長さの窓の、停留所ごとの平均を加えます。片方の窓にない停留所は「—」です。
- **書き出し。** CSV だけです。管理者は「スナップショットを作成」も使えます。ページには運行の目標（[analysis-tab.ja.md](analysis-tab.ja.md) の「路線の表」▸「目標」）と、管理者向けの[成績表](route-report-card.ja.md)もあります。

4つのサブタブは `sub_tab` で選びます。不明な値は「停留所順」を開きます。

| サブタブ | `sub_tab` | 内容 |
|---|---|---|
| 停留所順 | `stops`（既定） | 路線の順に、平均遅延の棒（5分の線つき）、平均、前の窓の平均、観測数。 |
| ダイヤ図 | `marey` | 系統の最新の観測日の各便の時間と距離の図。スクラバーで、運行中の便を帯と地図に示します。 |
| 地図 | `map` | 系統の停留所。スクラブ中は便の位置を遅れの色で示します。 |
| ダイヤ適合 | `timetableFit` | 1つの時間帯について、区間ごとの観測した走行時間を時刻表と並べます（[方法論](../methodology.md#主な指標)）。 |

- ダイヤ図は、スコープの日付を使わず、系統の最新の観測日を読みます。
- 時刻のある停留所がどれも同じ予定時刻の便は、出発時刻しか報告されていません。図から除き、注記で数えます（`mareyLayout.ts` の `plottableTrips`）。
- ダイヤ適合以外のサブタブは、棒が停留所ごとの平均で、原因を示さないと書きます。

## リクエストの経路

| エンドポイント | 取得元 |
|---|---|
| `GET /api/{agency_id}/route-shape?route=...&shape=...` | `compute_route_shape`（`pipeline/reports/map.py`）。系統で最も多い形状（または指定した形状）の、停留所ごとの平均出発遅延を、ライブの ClickHouse 走査で求めます。`variants` と `segments` も返します。集計による近道はありません。 |
| `GET /api/{agency_id}/reports/{ranking,on_time,worst_5min}` | 要約カード。`routes` は空にします。`on_time` の `reference` が過去90日を持ちます。 |
| `GET /api/{agency_id}/today/route/{route_code}/trips` | 1つのサービス日（既定は系統の最新の観測日）の、各便の停留所ごとの遅れ。上限は `MAX_ROUTE_TRIPS` です。 |
| `GET /api/{agency_id}/segments/timetable-fit?route=...` | 区間と時間帯ごとの走行時間（`api/routers/segments.py`）。 |

コード：`frontend/src/tabs/RouteDossier.tsx`、`RouteAnalysisTab.tsx`、`frontend/src/components/analysis/`、`components/charts/`（マレー図）、`api/routers/map.py`。

## 多言語対応（i18n）

この画面の文言は、`locales/{ja,en}.json` ではなく、`design` 名前空間（`frontend/src/i18n/design.ts`）にあります。`npm run lint:i18n` のキー照合は JSON だけを読むので、`design.ts` の照合は `frontend/src/i18n/design.test.ts` が行います。
