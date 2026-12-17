# 路線分析タブ

[English](route-analysis-tab.md) | 日本語

系統ごとのページは、「この系統のどこで遅れが積み重なるか」という1つの問いに答えます。
ここでは、ページに表示するもの、数値の出どころ、文言の多言語対応の注意点を書いています。

## 画面に表示するもの

ページのパスは `/agencies/:agencyId/routes/:routeCode` です（`frontend/src/tabs/RouteDossier.tsx`。遅延読み込みします）。読み手は、路線の一覧、コマンドパレット、ライブの便、ピン留めした系統、レポートの行のどこかから系統を選んで来ます。こうしたリンクはすべて `frontend/src/routes/destinations.ts` の `routeHref`/`routesHref` が作ります。

- **系統はページそのもので、絞り込みではありません。** パスの系統は `ScopeRouteContext`（`frontend/src/api/scope.ts`）を通して画面に届きます。ページを開いても、ほかの画面が引き継ぐような `routes` の絞り込みは書き込みません。スコープバーで別の系統を1つ選ぶと、その系統のページへ移り、サブタブと地図はそのまま残ります。複数選ぶと、路線の一覧を開きます。
- **スコープバー。** 共通のバーです。説明は [analysis-tab.ja.md](analysis-tab.ja.md#スコープバー) にあります。系統の項目はこのページの系統を示し、変更の印は付かず、リセットでも変わりません。「保存したビュー ▾」の最後に「マイ系統にピン留め」があります。停留所ごとの遅延、サマリーのカード、運行の目標のどれかが使った条件を、使われた条件として扱います。時刻は時間帯に譲ります。
- **サマリーのカード**（`RouteSummaryStrip`）。最初の1文で、その系統が事業者の中でどの位置にあるかを示します。続いて5つの数値を並べます。順位つきの平均遅延、定時率、5分超の割合とその件数、遅延の中央値と90パーセンタイル、観測数と期間です。数値は事業者全体の `ranking`、`on_time`、`worst_5min` のレポートを一覧ごと読んだものです。そのため、観測数の下限と除外の規則は路線の一覧と同じです。リンクから、その系統を時間（`trend`）と要因（`dwell_run`）で開けます。
  - 平均遅延、定時率、5分超の割合の下には、その系統の過去90日を、中立的なチップ（改善、ほぼ同じ、悪化）とともに示します。規則と示さない場合は、[analysis-tab.ja.md](analysis-tab.ja.md)の「路線の表」▸「過去の基準」にあります。判定のしきい値は `frontend/src/components/overview/storySentence.ts` にあります。
- **観測数の1文**（`StopSamplesNote`）。停留所ごとの平均がいくつの観測に拠っているかを範囲で示します。少数データの下限（`FEW_DATA_MIN_SAMPLES`）に届かない停留所があれば、そのことも示します。
- **運行経路の選択**（`RouteVariantPicker`）。系統で観測した GTFS の shape を、その割合とともに並べ、「逆方向」のボタンを添えます。方向は `direction_id` ではなく shape で見分けます。`direction_id` は任意の項目でよく空になり、方向ごとに別の系統コードで走らせるフィードもあるためです。shape が1つしかない系統では表示しません。選んだ経路は `?variant=<shape_id>` に入ります。
- **遅れが増える場所。** 隣り合う停留所の間で遅れが大きく増える2か所を、1文で示します。
- **前の期間と比較**（`?compare=1`）。`from` の前日で終わる同じ長さの期間について、同じ経路を取得し、停留所ごとの平均を横棒の横に加えます。停留所は停留所 ID と順番で対応させます。どちらかの期間にない停留所は「—」と表示し、補間した値は出しません。
- **書き出し。** メニューは CSV だけで、印刷はありません。読み込み中、エラーのとき、求めた比較がまだ届かないか失敗したときは、CSV を選べません。比較の期間が保存期間より前から始まるため比較できないときは失敗ではなく、CSV は選べます。管理者には「スナップショットを作成」も出ます（`screen: "route_page"`）。
- **ほかの機能のパネル。** 運行の目標（[analysis-tab.ja.md](analysis-tab.ja.md)の「路線の表」▸「目標」）と、管理者にだけ表示する系統の成績表（[route-report-card.ja.md](route-report-card.ja.md)）です。

4つのサブタブは `sub_tab` で選びます。知らない値なら「停留所順」を開きます。

| サブタブ | `sub_tab` | 表示するもの |
|---|---|---|
| 停留所順 | `stops`（既定） | 系統の順に1停留所1行で、0から始まる平均遅延の横棒と5分の線、小数1桁の平均、比較中なら前の期間の平均、観測数を示します。観測のない停留所も行を残し、その理由を示します。 |
| ダイヤ図 | `marey` | その系統が最後に観測された日の各便を、時間と距離の図に描きます。比較中は、1週間前の同じ日を背後に薄く描きます。1分刻みのスライダーで、その時刻に運行中の便を強調し、停留所のリボンと地図に位置を示します。 |
| 地図 | `map` | 系統の停留所を小さな地図に示します。スライダーを動かしている間は、便の位置を遅延で色分けして示します。 |
| ダイヤ適合 | `timetableFit` | 1つの時間帯について、時刻表の区間ごとの観測した走行時間を時刻表の値と並べます。系統の順に示し、順位は付けません。定義は[算出方法](../methodology.md#主な指標)にあります。 |

- **ダイヤ図はスコープの期間を使いません。** その系統が最後に観測された日を読みます。スコープの終了日は、その系統が走らなかった日であることがよくあるためです。
- **出発時刻だけの便。** 時刻のある停留所がすべて同じ予定時刻を持つ便は、フィードが出発時刻しか伝えていない便です。図、スライダー、地図から除き（`mareyLayout.ts` の `plottableTrips`）、除いた数を注記します。その日のどの便にも停留所ごとの時刻がないときは、図の代わりに、各便の出発時刻と終点の遅延の表を示します。
- **注意書き。** ダイヤ適合以外のサブタブには、次のことを1行で示します。横棒は停留所ごとの平均であること、区間の増加は両方の停留所で同じ便を対にしていること、始発からの区間は除いていること、これだけでは原因は分からないことです。
- **選んだ停留所。** 横のパネルに、全停留所の選択肢、選んだ停留所の平均遅延と観測数、その停留所の画面へのリンクを置きます。

古い URL の `/agencies/:agencyId/route-analysis` と `/agencies/:agencyId/analysis/where` は、`routes` がちょうど1つの系統を指すときはこのページへ、それ以外は路線の一覧へリダイレクトします（`frontend/src/routes/legacyRedirects.tsx`）。

## リクエストの経路

| フック | エンドポイント | 出どころ |
|---|---|---|
| `useRouteShape` | `GET /api/{agency_id}/route-shape?route=...&shape=...`（`api/routers/map.py`） | `pipeline/reports/map.py` の `compute_route_shape`。Postgres の `agg_route_daily` で系統があるかを確かめてから、ClickHouse の `updates` をその場で走査し、系統で最も多い shape（または指定した shape）について、停留所ごとの出発遅延の平均を求めます。形状と停留所名は `static_stops` と `static_shapes` から取ります。`variants` と `segments` も返します。事前集計を使う経路はありません。前の期間の2回目の呼び出しは、比較中だけです。 |
| `useReport`（`ranking`、`on_time`、`worst_5min`）、`useAgencies` | `GET /api/{agency_id}/reports/{type}`、`GET /api/agencies` | サマリーのカードです。どの一覧もすべての系統を順位づけるよう、`routes` を空にして求めます。過去90日の値は、`on_time` のレスポンスの `reference` にあります。 |
| `useRouteTrips` | `GET /api/{agency_id}/today/route/{route_code}/trips`（`api/routers/map.py`） | 1つの運行日について、各便の停留所ごとの遅延を ClickHouse から読みます。件数の上限は `MAX_ROUTE_TRIPS` です。日付の既定は、その系統が最後に観測された日です。1週間前の2回目の呼び出しは、比較中だけです。 |
| `useTimetableFit`（`components/analysis/timetableFitApi.ts`） | `GET /api/{agency_id}/segments/timetable-fit?route=...`（`api/routers/segments.py`） | 時刻表の区間ごと・時間帯ごとの走行時間と、その `definition` です。 |

## コードの場所

- `frontend/src/tabs/RouteDossier.tsx`：系統のページ、パスの系統、路線の一覧への引き渡し。
- `frontend/src/tabs/RouteAnalysisTab.tsx`：比較、運行経路、停留所の選択、サブタブ、スライダーの状態。
- `frontend/src/components/analysis/`：`RouteSummaryStrip.tsx`、`RouteStopDelay.tsx`、`RouteVariantPicker.tsx`、`TimetableFit.tsx`、`AnalysisMap.tsx`、`stopSeries.ts`（停留所の順序、前の期間との対応、横棒の目盛り）、`routeDossier.ts`（`previousWindow`）。
- `frontend/src/components/charts/`：`MareyDiagram.tsx`、`mareyLayout.ts`、`mareyScrub.ts`、`StopRibbon.tsx`。
- `api/routers/map.py` と `pipeline/reports/map.py`：route-shape と route-trips のエンドポイント。

## テスト

- フロントエンド：`frontend/src/tabs/RouteDossier.test.tsx`（パスの系統、選んだ系統へ画面を作り直さずに移ること、一覧への引き渡し）、`frontend/src/components/analysis/workflows.test.tsx`、`frontend/src/routes/legacyRedirects.test.tsx`、`StopDelayBars`、`stopSeries`、`MareyDiagram`、`mareyLayout`、`mareyScrub`、`TimetableFit` のそばにあるテスト。
- バックエンド：`tests/api/test_api_map.py`、`tests/clickhouse/test_range_updates_filter_ch.py`、`tests/unit/test_response_schema_ratchet.py`（レスポンスモデルのないエンドポイントとして `/route-shape` を挙げます）。
- 手で確かめるときは、事業者のデータを読み込んで分析し、`make serve` と `make frontend-dev` を実行します。路線を開いて系統の名前を押し、4つのサブタブ、比較、スコープバーでの別の系統の選択、CSV の書き出しを確かめます。

## 多言語対応（i18n）

- この画面自身の文言は `design` 名前空間（`frontend/src/i18n/design.ts`。`useTranslation("design")` で読みます）にあり、`locales/{ja,en}.json` にはありません。この画面に載る共通のコンポーネント（スコープバーや過去の基準の注記など）は、既定の名前空間を読みます。
- `design.ts` は `ja` と `en` のオブジェクトを TypeScript の中に持ちます。`npm run lint:i18n` のキーの対応の検査は JSON のファイルしか読みません。`design.ts` の対応は、代わりに `frontend/src/i18n/design.test.ts` が確かめます。このテストは `npm run test` と CI の `npm run test:coverage` で走ります。
- `npm run lint:i18n` の用語の検査は `design.ts` も対象にし、`npm run lint:i18n-strings` は名前を指定して `design.ts` を除きます。
