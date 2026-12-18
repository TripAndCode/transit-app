# 分析タブ（Analysis）

[English](analysis-tab.md) | 日本語

遅れの傾向を掘り下げて見たい読者のための画面です。いつ遅れるか（時間）、遅れが停留所で生まれるのか区間で生まれるのか（要因）、平日と土日祝でどう違うか（比較）、どの系統が最も遅いか（路線）に答えます。すべての画面が共有するスコープと、各数値に付く定義の刻印もここで説明します。

## 画面

| 画面 | パス | 問い | レポートの種類 |
|---|---|---|---|
| 時間 | `/agencies/:agencyId/time` | いつ遅れるか。時刻表ごとに、どの系統が遅れるか。 | `trend`、`route_delay`、`route_forecast` |
| 要因 | `/agencies/:agencyId/why` | 遅れは停留所で生まれるか、区間で生まれるか。 | `dwell_run`、雨と長い間隔のパネル |
| 比較 | `/agencies/:agencyId/compare`（`by=periods`） | 平日と土日祝は系統ごとにどう違うか。 | `compare_ranking` |
| 路線 | `/agencies/:agencyId/routes` | 選んだ指標で、どの系統が最も悪いか。 | `route_table` |
| レポート | `/agencies/:agencyId/reports` | [reports-tab.ja.md](reports-tab.ja.md)を参照 | `council_summary`、`delay_certificate` |

- 遅い区間、事業者の一覧（[network-tab.ja.md](network-tab.ja.md)）、成績表（[route-report-card.ja.md](route-report-card.ja.md)）は、それぞれ別の文書で説明します。
- レポートへのリンクはすべて、`frontend/src/routes/destinations.ts` の `reportHref` で作ります。

### 時間

- **`trend`** は見出しで答えを示します。平均遅延が最も大きい曜日と時間帯（信頼度の低い区分は除外済み）と、まとめた日数と観測数です。下には、曜日×時刻のヒートマップ、事業者の[注記](annotations.ja.md)つきの日別グラフ、時刻別のヒートマップが続きます。7つの時間帯は `api/range.py` の `TIME_BAND_RANGES` です。
- **`route_delay`** は、系統を平均遅延で並べ、遅延の色の4段階（5分以上、3.5〜5分、2.5〜3.5分、2.5分未満）に分けます。判定は表示している平均で行い、開くのは最も遅い段階だけです。専用のチップ（全種別、平日、土日祝）が `service` を決めます。下限は `MIN_GROUP_SAMPLES` です。
- **`route_forecast`** は、曜日×時間帯の格子か、1系統の詳細を示します。過去の週をまとめた季節ごとの目安で、予測ではありません。`ml_forecast` フラグがオンのときは、モデルの行が該当するセルを置き換えます（[ml-forecast.ja.md](ml-forecast.ja.md)）。10〜90パーセンタイルの範囲はセルにだけ示します。帯に平均した上下限は80%の範囲ではないためです。

### 要因

`dwell_run` は、各系統の遅れを、滞留（停留所に止まっている時間）と、停留所の間の走行時間に分けます。定義は方法論にあります（[主な指標](../methodology.md#主な指標)）。

- 停車の到着側と出発側は、それぞれ同じ種類のもっともらしい最新の読み取りで、遅れの補正を受けます。滞留には両側が必要で、到着より後に報告された出発だけを数えます。出発の最新のポーリングが、到着の最初のポーリング以降でなければなりません。順序は取得時刻、次にファイル名で決めます（`dep_observed`）。出発の報告がすべて到着より前のものは、以前の予測なので、滞留の標本になりません。走行時間には、この停車の到着と前の停車の出発が必要です（`pipeline/db.py` の `build_stop_visits_ch_sql`）。
- 各系統は100%の棒1本で、滞留が先頭です。`agg_route_daily_dwell_run` を読み、ライブへの切り替えはありません。時刻を持たないので、スコープバーは時間帯をロックします。
- `arr_delay` は `static_join` のフィードにしかありません。到着データを信頼できないときは、`available: false` と `unavailable_reason` を返します。表示できない分析は、原因とともに「表示できない分析」の一覧にまとめ、空のカードやゼロでは描きません。調査の状態を見られるのは管理者だけです。
- 雨のパネルは、`GET /api/config` が `weather_enabled` を返すときだけ読み込みます。長い間隔のパネル（`/headway_quality`）は、高頻度の系統がないときに、まず `no_high_frequency_routes` を示します。

### 比較

`compare_ranking` は、各系統の平日の平均と土日祝の平均を並べます。日の分け方は `route_delay` と同じで、系統には両側で10件を超える観測が必要です。スコープバーは曜日をロックします。

- 見出しは、どちらの日種別が遅いかと、その差を示します。各側の平均は、両方の日種別の観測数で系統に重みを付けます。そのため全体の差は、系統ごとの差の加重平均です（`pipeline/reports/rankings.py` の `summarize_compare`）。
- 系統ごとに1本のダンベル（平日は丸、土日祝はひし形）で、表示している差の順に並べます。どちらかが `FEW_DATA_MIN_SAMPLES` 未満なら、データ少の印を付けます。

## 問いごとの置き場

それぞれの問いは、1つの画面で全体を描きます。ほかの画面にあるのは短い形で、数えたスコープをそのまま引き継いでリンクします。

| 問い | 置き場 | 短い形 |
|---|---|---|
| どの系統が最も悪いか | 路線の表 | 概況の確認が必要な系統、レポートの期間まとめ、調査ノートのカード |
| 平日と土日祝 | 比較 | 概況の日種別の数値、調査ノートのカード |
| どの曜日・時刻か | 時間の `trend` のヒートマップ | 概況の最も重い時間帯 |
| 推移 | 時間の `trend` の日別グラフ | 概況のスパークライン、レポートのグラフ、調査ノートのカード |

## 路線の表

`RouteTableScreen.tsx` が `GET /api/{agency_id}/reports/route_table` を呼び、スコープ内の系統ごとに1行を受け取ります（`pipeline/reports/route_table.py` の `compute_route_table`）。

- **列。** 平均遅延、定時率、5分超の割合と件数です。95%区間が±5ポイントより広いときは、定時率に「誤差大」を付けます。
- **統計。** 観測数と早発率は、読者が「統計を表示」にチェックを入れたときだけ表示します。ブラウザごとの設定で、初期値はオフです。そのあいだ、観測の少ない数値にはデータ少の印を付けます。CSV はすべての列を出します。
- **並べ替え。** `sort` は `avg`、`on_time`、`late5_share`、`late5_count` です。`order=best` で逆順になります。
- **母集団は1つ。** 観測が `RANKING_MIN_SAMPLES` 未満の系統、廃止された系統コード、遅延が常にゼロの系統は、`sparse=1`、`retired=1`、`zero_delay=1` を付けない限り除きます。遅延ゼロの系統とは、`ZERO_DELAY_DAYS` 日にわたり `ZERO_DELAY_MIN_SAMPLES` 件以上の観測がすべて0秒の系統です（`zero_delay_route_codes`）。
- **過去の基準。** `route_table` と `on_time` は、系統ごとの過去90日の定時率と平均遅延を返します（`compute_route_references`）。示さない場合の規則は概況と同じです（[overview-tab.ja.md](overview-tab.ja.md) ▸ 過去 90 日の基準）。系統には100件の観測が必要で、時間帯は `not_aggregated` です。チップは「改善」「ほぼ同じ」「悪化」で、1ポイント未満の変化（`FLAT_MAX_DELTA_PP`）は同じとみなします。CSV は基準を最後の列に加えます。
- **目標。** `GET /api/{agency_id}/performance_standards` が目標を返すと、`PerformanceStandardPanel` を表示します。`on_time_pct` の目標は、表の定時率を100件の下限で判定します。運行実施の目標は、期間だけで見た系統の実施率で判定します（`pipeline/reports/performance_standard.py`）。下限に満たない系統や遅延がゼロだけの系統は判定せず、パネルが理由を書きます。

## スコープ

分析の画面は、どれも1つのスコープを URL で読み書きします（`frontend/src/api/scope.ts`）。バックエンドは `api/range.py` の `clamp_range_ctx` で同じ項目を検証します。ただし `late` と `early` は、各エンドポイントが自分で宣言します。

| 項目 | 値 |
|---|---|
| `from`、`to` | ISO 日付 |
| `dow` | `all`、`weekday`、`weekend`、または `mon`〜`sun` のカンマ区切り |
| `time_band` | 7つの時間帯、または `all` |
| `hour` | `0`〜`23`、または両端を含む範囲 `a-b` |
| `service` | `all`、`平日`、`土曜`、`日祝`、`土日祝` |
| `routes` | カンマ区切り、最大100 |
| `stop` | GTFS の `stop_id` |
| `dir` | `0` または `1`（`direction_id`） |
| `late`、`early` | 定時の許容秒数、`0`〜`3600`。`early` は `any` も取れる |

- **`dow` は正規形にします。** 重複を除き、月曜を先頭に並べます。グループと一致する並びは、そのグループに置き換えます。
- **`hour` と `time_band` は同時に使えません。** ブラウザでは `hour` が優先され、API は両方あると422を返します。
- **`service` は行ではなく日付を選びます。** 事業者のカレンダー（`pipeline/day_types.py`）でその日に走る時刻表で、観測の生の `service_type` ではありません。平日 / 土日祝の事業者では、`土曜` と `日祝` はどちらも土日祝の日付を選ぶので、共有したリンクが空になりません。
- **不正な値。** 画面の URL では既定値に戻り、API は422を返します。
- **画面ごとにスコープを覚えます**（`screenScope.ts`）。
- **`scope_applied`。** どのエンドポイントも、項目ごとに反映したかどうかの真偽値を返します（`api/scope_applied.py` の `SCOPE_FIELDS`）。`hour`、`stop`、`dir` は検証しますが、まだ反映するエンドポイントはありません。
- **`late`/`early`。** `on_time`、路線の表の定時率の列、`council_summary` が使います。指定がなければ `DEFAULT_PRESET`（`standard_m1_p5`、早発60秒まで・遅れ300秒まで）です。5分超の数値は固定のしきい値のままです。`council_summary` の運行実施の数値は `from`/`to` だけに従います。

### スコープバー

`frontend/src/components/scope/ScopeBar.tsx` は、アプリで唯一の絞り込み部品です。使う項目は画面ごとに宣言します。

- **ロック。** 画面が固定する項目は、灰色で表示し、理由を下に書きます。要因は時間帯を、比較は曜日をロックします。
- **使わない項目。** 応答の `scope_applied` が使っていない項目は、既定値のあいだ隠し、既定値と違うときは「この画面では使われません」と灰色で示します。
- **カバレッジ。** `GET /api/{agency_id}/scope/coverage` は、期間の日を観測済み、欠測、未集計に分けます。期間だけで決まります。
- **リセット。** 項目が既定値と違うと「リセット」が出ます。

## 定義の刻印

JSON のレポートと CSV にはすべて `definition` ブロックが付きます（`pipeline/reports/definition.py` の `DefinitionMeta`）。内容は方法論にあります（[定義の刻印](../methodology.md#定義の刻印)）。CSV の冒頭、協議会向けレポートの脚注、「集計のしかた」に表示します。守る規則は次のとおりです。

- **決して固定値にしません。** 許容秒数は、検証済みのリクエストの値から決めます。
- **`source` と `built_at`。** `live` はライブ集計で、`built_at` は null です（対象外（ライブ集計））。そうでなければ `built_at` は、analyze が事業者の集計を最後に書き直した時刻です。
- **`value_basis`** は常に `feed_prediction` です。`prediction_validations` は最新の検証を示します（[prediction-validation.ja.md](prediction-validation.ja.md)）。
- **`timetable_versions`。** 有効な時刻表ごとに、対象の日数を、zip 名と `content_hash`（16進8桁）で示します。同じハッシュの2つの名前は、同じ時刻表です。
- **`source_mix`。** 事業者ごとに、期間の日を、観測の大半がアーカイブから来た日、ライブの経路から来た日、どちらもない日に数えます。同数ならライブとします。日数で数えるのは、ライブの日の観測がアーカイブの日よりずっと少ないためです。
- **`feed_quality`。** 期間の事業者全体の取得率と補正の割合を、事業者一覧の規則で数えるので、レポートと一覧が一致します。計算できない値は、理由とともに null です。
- **出典表記。** どの CSV も、冒頭の最後に、オープンデータの出典を1セルで書きます（`pipeline/data_sources.py` の `credit_line`）。言語は、CSV・xlsx・pptx の出力にある `lang` で決まります。

## リクエストの経路

`useReport` が `GET /api/{agency_id}/reports/{report_type}` を呼びます（`api/routers/reports.py` の `get_report`、計算は `pipeline/reports/`）。予測は `/forecast/overview` と `/forecast/heatmap` を使います。

- レポートは、集計済みの `agg_*` を読み、`time_band` があるとライブの ClickHouse 走査に切り替えます。`hourly_heatmap` は `routes` があるときも、`route_table` はヒストグラム両端の区間にかかる定時の範囲でも走査します。`dwell_run` は走査せず（`time_band_supported: false`）、`delay_certificate` は常に走査します。
- `?format=csv` は、`_REPORT_CSV_COLUMNS` の日本語の見出しで UTF-8 BOM 付きの CSV を流します。

## コードの場所

- `frontend/src/tabs/AnalysisTab.tsx`、`components/analysis/WhyAnalyses.tsx`、`tabs/RouteTableScreen.tsx`：画面です。
- `frontend/src/components/scope/ScopeBar.tsx`、`api/scope.ts`：スコープバーと URL のスコープです。
