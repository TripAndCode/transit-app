# 分析タブ（Analysis）

[English](analysis-tab.md) | 日本語

時間・要因・比較の各画面のレポート、路線の表、それらが共有するスコープについて書いています。
これらのレポート、スコープバー、定義の刻印を変更する前に読んでください。

## 画面

| 画面 | パス | 答える問い | レポートの種類 |
|---|---|---|---|
| 時間 | `/agencies/:agencyId/time` | いつ遅れるか。ダイヤごとに、どの系統が遅れるか | `trend`、`route_delay`、`route_forecast` |
| 要因 | `/agencies/:agencyId/why` | 遅れは停留所で生じるのか、停留所の間で生じるのか | `dwell_run`。雨と長い間隔のパネルが付きます |
| 比較 | `/agencies/:agencyId/compare`（既定の `by=periods`） | 平日と土日祝で、系統ごとにどう違うか | `compare_ranking` |
| 路線 | `/agencies/:agencyId/routes` | 選んだ指標で見て、どの系統が悪いか | `route_table` |
| レポート | `/agencies/:agencyId/reports?doc=council` または `?doc=certificate` | [reports-tab.ja.md](reports-tab.ja.md) を参照 | `council_summary`、`delay_certificate` |

- 時間とレポートの各ドキュメントには、レポートの切り替えボタンがあります。押すと `report` を書き換え、スコープはそのまま残します。要因と比較は、リンクの `report` が何であっても、1つのレポートを全幅で表示します。
- これらの画面のほかのビューは、別のドキュメントで扱います。要因の遅い区間（`by=segments`）、比較の事業者一覧（[network-tab.ja.md](network-tab.ja.md)）、計画本数の地図、乗り継ぎの一覧、路線の画面の管理者向け成績表（[route-report-card.ja.md](route-report-card.ja.md)）です。
- レポートへのリンクはすべて `frontend/src/routes/destinations.ts` の `reportHref` を通り、その種類を載せる画面を開きます。知らない種類なら概況を開きます。
- 古い URL は、削除日まで、クエリ文字列を保ったままリダイレクトします。一覧は `frontend/src/routes/legacyRedirects.tsx` と `retiredReports.ts` にあります。`LEGACY_REDIRECTS_REMOVE_AFTER` を過ぎると、定期実行の `nightly-extended` ワークフローが失敗します。

どのレポートの本体にも、共通の動きがあります。

- 結果が空のときは、効いている絞り込みを示し、当てはまる回復の操作だけを出します（`frontend/src/components/emptyStateRecoveries.ts`）。
- 開いているレポートが使わなかった条件は、スコープバーで灰色になります（[スコープバー](#スコープバー)を参照）。
- 管理者には、行のあるレポートの下に生の行を折りたたんで表示します。`trend` と `route_forecast` は除きます。

### 時間

- **`trend`** は、レポート名の代わりに答えを見出しにします。平均遅延が最も大きい曜日と時間帯（`dow_band.worst`。信頼度の低い区分は除いてあります）、その平均、集めた日数と観測数を示します。`worst` がないときや1日だけのときは、レポート名のままです。その下に、「時刻別」「時間帯別」のグラフを添えた曜日×時刻のヒートマップ、事業者の[注記](annotations.ja.md)を載せた日ごとのグラフ、時刻ごとのヒートマップが続きます。時間帯は `time_band` の絞り込みと同じ7つで、`api/range.py` の `TIME_BAND_RANGES` から作ります。
- **`route_delay`** は、平均遅延で並べた系統の一覧1つです。全種別・平日・土日祝の独自のダイヤのチップを持ち、`service` に結びつけています。スコープバーは、カレンダーにその区分がある事業者にしか土日祝を出さないので、このチップを置いています。スコープバーで土曜や日祝を選んでいるときは、どのチップも選ばれていない状態になります。
  - 一覧は、遅延の色の段階に合わせて4つの帯に折りたたみます。5分以上、3.5〜5分、2.5〜3.5分、2.5分未満です。各系統は、表示どおりの小数1桁の平均で振り分けます。空の帯は出さず、最も遅い帯だけを開きます。
  - 帯は、並べ替えた1つの一覧を切り分けたものです。そのため順位は帯をまたいで続きます。閉じた帯は、開くまで行を描きません。帯は表の行数の上限を使わないためです。スコープを変えると、一覧は閉じた状態に戻ります。
  - 下限は `RANKING_MIN_SAMPLES` ではなく `MIN_GROUP_SAMPLES` です。ダイヤで分けると、系統ごとの観測が少なくなるためです。土日祝は事業者の週末と祝日の日付を取るので、平日の祝日も土日祝に入ります。
- **`route_forecast`**（`frontend/src/components/RouteForecastSection.tsx`）は、事業者全体の曜日×時間帯の表を示します。系統がちょうど1つ選ばれているときは、その系統の詳細を示します。スコープバーはありません。独自の系統の選択が共通の `routes` を書き換え、ほかの条件は効きません。
  - 表は、過去のすべての週を曜日と時刻ごとにまとめたものです（`agg_route_hour_dow`）。季節性による基準値であり、予測ではありません。どちらのレスポンスも、そのことを書いた `disclaimer` を持ちます。
  - `ml_forecast` フラグがオンのときは、新しいモデルの行が該当するセルを置き換え、`source: "ml"` の印が付きます（[ml-forecast.ja.md](ml-forecast.ja.md)）。10〜90パーセンタイルの範囲はそのセルにだけ示し、時間帯の帯には示しません。複数の時刻で平均した上下限は、80% の範囲にならないためです。
  - 拠りどころの日付も表示します。`forecast_days`、`history_from`/`history_to`、スパークラインの `recent_from`/`recent_to` です。

### 要因

`dwell_run` は、系統ごとの遅れを、停留所に止まっている時間（滞留時間）と停留所の間を走る時間（走行時間）に分けます。どちらの定義も算出方法にあります（[主な指標](../methodology.md#主な指標)）。2つの値は、次のように到着と出発を対にして求めます。

- フィードは、停留所への到着と出発を別々のポーリングで伝えます。便の最後の停留所は到着だけです。analyze は、停留所への訪問（便、運行日、停留所）ごとに、`pipeline/db.py` の `build_stop_visits_ch_sql` で両者を対にします。どちらの側も、あり得ない遅延を除いたうえで、その種類の最新の読み取りを使います。
- 滞留時間には訪問の両側が必要です。数えるのは、到着より後にフィードが伝えた出発だけです。出発の最新のポーリングが、到着の最初のポーリング以降でなければなりません。順序は取得時刻、次にファイル名で決めます（`dep_observed`）。
- すべてのポーリングが到着より前にある出発は、バスが着いた時点でまだ残っていた予測です。その訪問は滞留時間の標本になりません。
- 走行時間には、この訪問の到着と、1つ前の訪問の出発が必要です。前の出発はどう伝えられたものでも構いません。そのため終点にも走行時間があります。

画面の表示は次のとおりです。

- 各系統を100%の横棒1本で示します。滞留時間の割合を先に置き、その割合で並べます。表は「グラフ」「表」の切り替えボタンで開きます。
- このレポートは `agg_route_daily_dwell_run` を読み、ライブ集計には切り替わりません。この分け方は時刻を持たないので、要因の画面は時間帯を1日全体に固定します。スコープバーはこの条件を固定して示し、行の下に理由を表示します。
- `arr_delay` があるのは `static_join` のフィードだけです。事業者の到着データを信頼できないときは、レスポンスが `available: false` になり、`pipeline.strategies.static_join.coverage_gap` による `unavailable_reason` を返します。値は `feed_unsupported`、`probe_refuted`、`probe_expired`、`never_probed` のいずれかです。`last_checked` は最後に確認した日（日本時間）です。
- 滞留時間の標本も走行時間の標本もない系統は除きます。スコープに系統があるのにすべてが除かれたときは、`available` を保ったまま `no_paired_samples` を返します。
- 表示できない分析は、最後の「表示できない分析」の一覧に、理由とともにまとめます（`components/analysis/notShown.ts`）。空のカードやゼロとしては描きません。確認の状態と日付は管理者にだけ見せ、一般の読み手には中立的な1行だけを示します。
- 雨のパネルは、`GET /api/config` が `weather_enabled` を返している間だけ表示し、データを取得します。
- 長い間隔のパネル（`/headway_quality`）も、同じ `unavailable_reason` と `last_checked` を持ちます。期間中に有効などの時刻表も系統を高頻度と分類していないときは、ほかの理由より先に `no_high_frequency_routes` を返します。各日は、その日に有効な時刻表で判定します。判定できなかった日（`days_timetable_not_kept`）と、予定の待ち時間がない日（`days_scheduled_wait_not_kept`）を数え、パネルはその両方を表示します。

### 比較

`compare_ranking` は、系統ごとに平日の平均と土日祝の平均を並べます。

- 日付は `route_delay` と同じように分けます。そのため、それぞれの側はそのダイヤの `route_delay` と一致します。系統は、両側で観測が10件を超えている必要があります。このレポートは2つのダイヤを自分で並べるので、スコープバーは曜日をすべての日に固定します。
- 見出しが答えです。一覧の系統全体で、どちらのダイヤがどれだけ遅いか、両方の平均、それぞれが拠る日数と観測数を示します。数値はレスポンスの `compare_summary` です（`pipeline/reports/rankings.py` の `summarize_compare`）。各側の平均では、どの系統にも、両方のダイヤを合わせた観測数で重みを付けます。そのため系統の重みは両側で同じになり、全体の差は各系統の差の加重平均になります。
- 一覧の上に、それぞれのダイヤで遅い系統の数と、差のない系統の数を文章で示します。
- 一覧は、分を単位とする1本の軸の上に、系統ごとにダンベル型の図を1つずつ描きます。平日は丸、土日祝はひし形で、色だけでなく形でも見分けられます。系統は表示された差の大きい順に並びます。上位10件を表示し、残りは折りたたみます。どちらかの側の観測が `FEW_DATA_MIN_SAMPLES` に届かない行には、少数データの印が付きます。
- 画面は API の上限（`REPORT_ROWS_MAX`）まで要求するので、比べたすべての系統に順位が付きます。

## 問いごとの置き場

4つの問いは、それぞれ1つの画面だけで全体を示します。ほかの場所では短い形で示し、その画面へリンクします。リンクは、短い形を数えたときのスコープから `reportHref` で作ります。そのため、移った先でも同じ数値が出ます。

| 問い | 置き場 | そこへリンクする短い形 |
|---|---|---|
| どの系統が悪いか | 路線の表（`route_table`） | 概況の確認が必要な系統（表の先頭の行そのもの）、レポートの期間のまとめの一覧、調査ノートの順位と定時率のカード |
| 平日と週末の違い | 比較（`compare_ranking`） | 概況のダイヤ別の数値、調査ノートの平日・週末のカード |
| どの曜日と時刻か | 時間の `trend`（曜日×時刻のヒートマップと時刻ごとのヒートマップ） | 概況の遅れが最も大きい時刻のカードと事実の行 |
| 推移 | 時間の `trend`（日ごとのグラフ） | 概況のスパークライン、レポートの期間のまとめのグラフ、調査ノートの推移のカード |

次のものは、それぞれ別の問いに答えるので、意図して残しています。

- 時間の `route_delay` は、ダイヤを1つずつ選んで系統を並べます。`compare_ranking` は両側で十分に観測された系統だけを残すので、その写しではありません。
- 系統の予測は、スコープの期間ではなく、過去のすべての週をまとめて今後の日を示します。
- ライブの時刻ごとの平均遅延は、1台の車両の今日の便です。
- 概況の遅延の集中は、期間全体の遅延に占める割合で系統を並べます。路線の表にこの並べ替えはありません。
- レポートの期間のまとめは、印刷する期間の文書なので、グラフと10行の一覧を残します。
- 調査ノートのカードは、保存したスレッドの中の答えとして残し、それぞれが置き場へリンクします。

短い形では、各系統の前の期間からの変化、中程度と軽度の帯の件数、1つの時刻の系統を省きます。路線の表には1時刻だけのスコープがありません。時間帯を選ぶと、その時刻を含む帯に絞れます。

## 路線の表

`frontend/src/tabs/RouteTableScreen.tsx` は、`GET /api/{agency_id}/reports/route_table` に、スコープ全体について系統ごとに1行を求めます（`pipeline/reports/route_table.py` の `compute_route_table`）。

- **列。** 平均遅延、定時率、5分を超えて遅れた出発の割合と件数、観測数です。95% 区間が ±5 ポイントより広い定時率のセルには「誤差大」のバッジを付けます。早発の割合は、定義の `early_departure_sec` より早い出発を数えます。並べ替えには使えません。
- **統計は求めに応じて。** 観測数と早発の割合は、読み手が「統計を表示」にチェックを入れている間だけ表示します。ブラウザごとの1つの設定（`frontend/src/api/statisticsPref.ts`。既定はオフ）が、この表、系統の遅延一覧、要因と長い間隔のパネル、期間のまとめの統計の列を切り替えます。共有のスナップショットには出しません。件数を隠している間は、観測の少ない数値に少数データの印を付けます。少ない観測の数値が確かなものに見えないようにするためです。CSV の書き出しには、すべての列が残ります。
- **並べ替え。** `sort` が指標を選びます。`avg`、`on_time`、`late5_share`、`late5_count` です。注意が要る系統が先に来て、`order=best` で逆になります。以前の系統の一覧を指す `report` は、その一覧と同じ並びで表を開きます（`destinations.ts` の `routeTableView`）。
- **どの並べ替えでも母集団は1つ。** 観測が `RANKING_MIN_SAMPLES` 回未満の系統は、`sparse=1` がない限り除きます。廃止された系統コードと、常に遅延ゼロしか伝えない系統は、`retired=1` や `zero_delay=1` がない限り除きます。これらは画面のパラメータで、`reports/route_table` API では `include_sparse`、`include_retired`、`include_zero_delay` です。それぞれの件数（`retired_rows`、`zero_delay_rows`）は、表が順位づけるすべての系統について数えます。そのため、並べ替えやページで変わりません。
  - 遅延ゼロの系統とは、すべての観測がちょうど 0 秒の系統です。窓の中の事業者の最終日までの `ZERO_DELAY_DAYS` 日以上、かつ `ZERO_DELAY_MIN_SAMPLES` 件以上の観測で判定します（`pipeline/route_catalog.py` の `zero_delay_route_codes`）。こうしたフィードは遅延を伝えず、時刻表をそのまま返しています。
- **ページ送り。** 画面は `REPORT_ROWS_MAX` 行を求め、20系統ずつページに分けます。順位はページをまたいで続きます。書き出しにはすべての系統が入り、横棒の長さは表全体を基準にします。
- **文脈。** 見出しの下の1行が、集計の期間と観測数の下限を示します。概況のより短い期間の数値と取り違えないためです。表の下には、定時の定義と、「5分超」が何を数えるかを示します。
- **過去の基準。** `route_table` と `on_time` のレスポンスは `reference` を持ちます。一覧の各系統について、期間の前日までの90日間の定時率と平均遅延を、同じスコープと定時の範囲で求めたものです（`compute_route_references`）。
  - 示さない場合の規則は概況と同じで、`pipeline/reports/reference.py` にあります（[overview-tab.ja.md](overview-tab.ja.md) ▸ 過去 90 日の基準）。選んだ日の5分の4以上にフィードのデータが必要です（`insufficient_days`）。系統には100件の観測が必要です（`insufficient_samples`）。一度も観測されていない系統は `no_data` です。時間帯や、ヒストグラムの両端の区間にかかる定時の範囲は `not_aggregated` です。
  - 定時率のセルには、「改善」「ほぼ同じ」「悪化」の中立的なチップを付けます。1ポイント（`FLAT_MAX_DELTA_PP`）未満の差は「ほぼ同じ」です。概況のように数値に対する割合で判定しないのは、定時率がすでに割合だからです。
  - CSV には、基準の定時率と、それがないときの理由を、最後の2列として加えます。
- **目標。** `PerformanceStandardPanel` は表に続いて表示し、系統のページではその系統だけについて表示します。`GET /api/{agency_id}/performance_standards` が目標を返すまでは何も描きません。
  - `on_time_pct` の目標は、表と同じ定時率で、100件の観測の下限のもとで判定します。対象はページのスコープから系統の絞り込みを外したものです。
  - `service_delivered_pct` と `vehicle_km_delivered_pct` の目標は、ページの日付だけについて、系統の運行率で判定します（`pipeline/reports/performance_standard.py`）。
  - 下限に届かない系統や、フィードが遅延ゼロしか伝えない系統は判定しません。その行の `not_judged` が理由を示し、パネルは判定の代わりにそれを表示します。
- **色。** 横棒の色と長さは、表示した数値を小数1桁に丸めた値から決めます。そのため、同じ数値を表示する2行は同じ色になります。

## スコープ

どの分析画面も、URL にある共通のスコープを `frontend/src/api/scope.ts` で読み書きします。バックエンドは、同じパラメーターを `api/range.py` の `clamp_range_ctx` で検証します。`late`/`early` だけは例外で、各エンドポイントが自分で宣言します。

| パラメーター | 値 |
|---|---|
| `from`, `to` | ISO 形式の日付 |
| `dow` | `all`、`weekday`、`weekend`、または `mon`…`sun` のカンマ区切り |
| `time_band` | 7つの時間帯のいずれか、または `all` |
| `hour` | `0`〜`23`、または両端を含む範囲 `a-b` |
| `service` | `all`、`平日`、`土曜`、`日祝`、`土日祝` |
| `routes` | カンマ区切りで100件まで |
| `stop` | GTFS の `stop_id` |
| `dir` | `0` または `1`（`direction_id`） |
| `late`, `early` | 定時の許容幅（秒、`0`〜`3600`）。`early` は `any` も受け付け、早発をすべて定時とします |

フロントエンドとバックエンドは、次の規則を共有します。

- **`dow` は正規形にします。** 一覧は重複を除き、月曜始まりの順に並べます。グループとちょうど一致する一覧は、そのグループになります。`mon,…,fri` は `weekday`、`sat,sun` は `weekend`、7日すべては `all` です。
- **`hour` と `time_band` は同時に使えません。** ブラウザでは `hour` を優先します。リクエストが両方を持つと、API は 422 を返します。
- **`service` は行ではなく日付を選びます。** 値は、事業者自身のカレンダー（`pipeline/day_types.py`）でその日が走るダイヤです。観測の生の `service_type` ではありません。`resolve_service_dates` が、リクエストごとに1回、期間内の日付に変換します。平日と土日祝に分かれた事業者では、`土曜` と `日祝` はどちらも土日祝の日付を選びます。そのため、事業者をまたいで共有したリンクが空になることはありません。
- **無効な値。** ページの URL にある無効な値は、その条件の既定値に戻ります。API は 422 を返します。
- **ほかのパラメーターは残ります。** `scope.ts` は自分のパラメーターだけを書くので、`report`、`sort`、`by`、`doc`、`sub_tab`、`compare` はスコープを変えても残ります。事業者を切り替えると、行き先の画面と `by`、`doc` が残ります（`agencySwitchHref`）。
- **画面ごとにスコープを持ちます。** レール、タブバー、パレットは、その画面が事業者について最後に示したスコープで画面を開きます（`frontend/src/api/screenScope.ts`）。記録は sessionStorage にあり、URL が明示したパラメーターだけを持ちます。そのため、既定の期間は日々進みます。

これらの画面の裏にあるどのエンドポイントも `scope_applied` を返します。`api/scope_applied.py` の `SCOPE_FIELDS` のフィールドごとに、レスポンスがそれを反映したかどうかを真偽値で示します。

- **宣言の場所。** レポートごとの集合は `api/routers/reports.py` の `_REPORT_HONOURS` です。概況、事業者一覧、地図は、それぞれのルーターで宣言します。
- **`late`/`early`。** `on_time`、`route_table` の定時率の列、`council_summary` が適用し、`early` は早発のしきい値も動かします。指定がない側は、既定のプリセットの値になります（`DEFAULT_PRESET`、`standard_m1_p5`。早発60秒以内、遅れ300秒以内で、`frontend/src/api/onTimeDefault.json` が同じ値を持ちます）。`early=any&late=60` は `legacy_60s` の範囲です。5分超の数値は、固定のしきい値のままです。
- **分かれる数値。** `council_summary` は `delivered_scope_applied` も返します。運行率の数値は事業者ごとの集計から来て、`from`/`to` だけを反映します。そのため、より狭い絞り込みのもとでは、事業者全体の数値だと明記します。
- **まだ反映しないもの。** `hour`、`stop`、`dir` は受け付けて検証しますが、どのエンドポイントも反映しません。系統の出発を日付と時刻ごとに持つ集計がなく、`direction_id` を持つ集計もないためです。

### スコープバー

`frontend/src/components/scope/ScopeBar.tsx` は、アプリで唯一の絞り込みのコンポーネントです。概況、路線、時間、要因、比較、レポートの期間のまとめは、スコープを、ラベル付きの条件を並べた1行として表示します。たとえば `期間 [9/1〜9/28 28日] 曜日 [すべて] 時間帯 [全日] 系統 [すべて]` です。順序は、期間、曜日、時刻表、時刻、系統、停留所、方向、定時の許容幅、早発の許容幅です。絞り込みを持つほかの画面も、同じバーを使います。

| 画面 | スコープ | 使う条件 | 保存したビュー / ピン留め |
|---|---|---|---|
| 系統のページ | URL のもの。ページの系統が基準で、変更の印もリセットもありません | いずれかの節が使ったもの（`mergeScopeApplied`） | あり。メニューの最後に「マイ系統にピン留め」 |
| ライブ | URL のもの。系統を変えると地図の選択も外れます | `LIVE_SCOPE_APPLIED`：系統と定時の範囲 | なし |
| 比較 ▸ 事業者 | URL のもの | エンドポイントの `scope_applied`。返るまでは期間だけ | なし |
| 停留所（全事業者） | URL のもの。事業者の外にあります。曜日の操作は `day_type` を書き、`dow` には触れません | 期間と、時刻表の曜日区分としての曜日 | なし |
| 路線軸（全事業者） | URL のもの。事業者の外にあります | 期間だけ | なし |
| 調査ノート | 開いているスレッドの `filter_ctx`。新しいスレッドは URL のものから始めます | `THREAD_SCOPE_APPLIED`：スレッドが保存する条件 | なし |
| 要因 ▸ 遅い区間 | 独自のもの（`slowZoneScope`）：曜日区分、出発の時間帯、すべての系統、直近の完全な週 | `SLOW_ZONE_APPLIED`：曜日と時間帯 | なし |

系統の予測、遅延の記録、計画本数の地図、乗り継ぎには、バーがありません。

バーの動きは次のとおりです。

- **固定した条件。** 条件を固定する画面は、それを `locked` として渡します。その条件は灰色で表示し、押しても開かず、リセットでも変わりません。行の下の1行が理由を示します。要因は時刻を、比較の平日と土日祝の比較は曜日を固定します。
- **使われない条件。** 各画面は、メインのレスポンスの `scope_applied` を渡します。画面が使わなかった条件は、既定値の間はバーに出さず、既定値と違うときは「この画面では使われません」と灰色で示します。何も渡さない画面は、すべての条件を使うものとして扱います。画面の再読み込み中は、バーが最後の答えを保つので、表示が揺れません。分析タブは、レポートのレスポンスが画面に出てから、その対応表を渡します。
- **カバレッジ。** `GET /api/{agency_id}/scope/coverage`（`pipeline/reports/feed_coverage.py`）が、期間の日を、観測あり、欠け、未集計に分けます。キーは期間だけで、曜日や時刻表の絞り込みでは変わりません。そのため、平日の絞り込みがデータの欠けに見えることはありません。期間は「30日・観測28日」のように表示します。
- **操作のデータ。** 操作を開くと、`GET /api/{agency_id}/scope/summary`（`pipeline/reports/scope_summary.py`）が、`agg_route_daily_dist` だけから数値を返します。期間の操作の日ごとの棒、曜日ごとと系統ごとの平均、遅れの許容幅ごとの定時率です。どの数値も、それを選ぶための条件自体は無視します。この集計は時刻、停留所、方向を持ちません。そのため、それらを指定しているときは、数値が1日全体のものだと示します。
- **適用。** 1つを選ぶ操作は、すぐに書き込みます。曜日と系統の操作は、選択をそれぞれの「適用」まで保留します。作りかけの選択が画面に届くことはありません。
- **保存したビューとリセット。** 誰でも、名前を付けたビューをこのブラウザに保存できます（`PresetMenu`）。「リセット」は、表示している条件が既定値と違うときに現れ、バーが表示するすべての条件を戻します。
- **プロパティ。** `source` は、別のスコープとその書き込み先に差し替えます（調査ノート）。`actions={false}` は、保存したビューとピン留めを外します。`figures={false}` は、要約とカバレッジの読み取りを省きます。1つの事業者の期間で数えない画面のためです。`screen` は、URL のスコープより狭い範囲にしか答えない画面に、バーを合わせます。

## 定義の刻印

すべての JSON のレポートと CSV の書き出しは、`definition` のブロックを持ちます（`pipeline/reports/definition.py` の `DefinitionMeta`）。読み手に何を示すかは、算出方法に一覧があります（[定義の刻印](../methodology.md#定義の刻印)）。刻印は、CSV の前書き、協議会向けレポートの脚注、遅延の記録の要約、各画面の「集計のしかた」（`DefinitionMetaBlock`）に表示します。刻印を正しく保つ規則は次のとおりです。

- **決め打ちせず、毎回求めます。** 許容幅は `get_report` が検証するのと同じパラメーターから求めます。そのため、許容幅を変えた書き出しが、既定値のものとして読まれることはありません。`preset` が範囲の名前で、リクエストに指定がなければ `standard_m1_p5` です。
- **`source` と `built_at`。** 行がライブ集計から来るとき、`source` は `live` です（`pipeline/reports/rankings.py` の `report_reads_aggregates`）。このとき `built_at` は null で、刻印は「対象外（ライブ集計）」と示します。それ以外では、`built_at` は analyze がその事業者の集計を最後に書き換えた時刻です（`agg_table_state`）。`stamp_build` は行より先にこれを読み、analyze がより新しい構築を記録していれば、計算のキャッシュを消します。
- **`pre_floor_methods`。** 事業者の保存期間の下限より前の日付は、それを作った算出方法のままです。刻印は、その方法が現在のものと違うときか、記録がないときにだけ示します。
- **`value_basis`** は常に `feed_prediction` です。数値は、フィードが最後に予測した遅延から求め、観測した通過からは求めません。`prediction_validations` は、リクエストの日付にかかわらず、各事業者で記録した最新の検証を示します（[prediction-validation.ja.md](prediction-validation.ja.md)）。
- **`timetable_versions`。** 有効だった各時刻表と、それがリクエストの何日分にあたるかです。版は zip の名前と `content_hash` で示します。`content_hash` は、アーカイブがその名前に対応づけた内容の、先頭8桁の16進数です。2つの名前が同じハッシュなら、同じ時刻表です。
  - ハッシュは Postgres の写し `static_version_contents` から読み、ClickHouse からは読みません。
  - 集計の数値に付ける場合、名前がその内容に対応づけられた後で集計を作り直したときだけハッシュを付けます。
  - ライブ集計は、analyze と同じように、各観測をその運行日に有効な時刻表に振り分けます（`pipeline/live_filing.py`）。そのため、ライブ集計と集計の数値は一致します。
- **`source_mix`。** 事業者ごとに、観測の大半がアーカイブから来た日、ライブの経路から来た日、どちらもない日の数です。同数ならライブとします。観測数ではなく日数で数えるのは、ライブの日の観測がアーカイブの日よりずっと少ないためです。
- **`feed_quality`。** 期間中の、事業者全体の観測カバー率とあり得ない値の割合です。数値を狭める絞り込みがあっても、事業者全体で示します。規則は事業者一覧の比較可能性の条件と同じです（`compute_agency_feed_quality`）。そのため、レポート、事業者一覧、フィード品質スコアカードの月は、同じ日について一致します。3つとも、カバー率は一覧のどれかの事業者が観測した最新の日で区切り、あり得ない値の割合は期間全体で数えます。求められない数値は 0 にせず、null と理由を返します。協議会向けレポートは自分で読まず、事業者一覧のキャッシュした行を使います。
- **クレジット。** レポートの CSV の前書きは、数値の元になったオープンデータのクレジットを1セルで最後に置きます（`pipeline/data_sources.py` の `credit_line`）。内容はフロントエンドの `dataSources.json` と `credits.*` のキーから読みます。前書きの中でこの行だけは UI の言語で書きます。ふつうのダウンロードはブラウザの `Accept-Language` を送るので、CSV のリンクは `lang` を付けます。`lang` が使えるのは `format=csv`、`xlsx`、`pptx` だけで、それ以外では 400 になります。期間の注記は、クレジットのすぐ上に並びます（[annotations.ja.md](annotations.ja.md)）。

## リクエストの経路

| フック（`frontend/src/api/hooks.ts`） | エンドポイント | 出どころ |
|---|---|---|
| `useReport` | `GET /api/{agency_id}/reports/{report_type}`（`get_report`） | `pipeline/reports/rankings.py`、`route_table.py`、`dwell_run.py`、`council.py` |
| `useForecastOverview`、`useForecastHeatmap` | `GET /api/{agency_id}/forecast/overview`、`/forecast/heatmap` | 読むたびにまとめ直す `agg_route_hour_dow`。フラグがオンなら `agg_route_forecast_ml` も |
| `useScopeSummary` | `GET /api/{agency_id}/scope/summary` | `pipeline/reports/scope_summary.py`。Postgres だけ |
| `useScopeCoverage` | `GET /api/{agency_id}/scope/coverage` | `pipeline/reports/feed_coverage.py`。Postgres だけ |
| `useDelayRecordTrips`、`useDelayRecordStops` | `GET /api/{agency_id}/delay_record/trips`、`/stops` | `pipeline/reports/delay_record.py`。ClickHouse のライブ走査（[reports-tab.ja.md](reports-tab.ja.md)） |

`get_report` の読み方は次のとおりです。

- 各レポートは、既定では事前集計の `agg_*` を読みます。`time_band` があるときは、ClickHouse のライブ走査に切り替えます。`hourly_heatmap` は `routes` の絞り込みでも走査します。`agg_hour_daily` がすべての系統をまとめているためです。`route_table` は、ヒストグラムの両端の区間にかかる定時の範囲でも走査します。
- `dwell_run` はライブ走査をしません。時間帯を指定したリクエストには `time_band_supported: false` を返します。`delay_certificate` は常にライブ走査です。1本ずつの出発を持つ集計がないためです。
- 系統ごとのレポートは、どれもその系統のすべての観測について1行です。生の `service_type` で分けることはありません。
- 系統の一覧は、廃止された系統コードと遅延ゼロの系統を、指定がない限り除きます（`pipeline/route_catalog.py` の `route_list`）。両方にあたるコードは、廃止として数えます。
- `on_time` の行は `margin_pp` を持ちます。95% のウィルソン区間の半幅をポイントで表したもので、「誤差大」のバッジに使います。
- `?format=csv` は、同じ行を UTF-8（BOM 付き）の CSV として返します。列の見出しは、`api/routers/reports.py` の `_REPORT_CSV_COLUMNS` にある日本語です。

## コードの場所

- `frontend/src/tabs/AnalysisTab.tsx`：時間の外枠、レポートの切り替え、各レポートの本体。
- `frontend/src/components/analysis/WhyAnalyses.tsx`：要因の3つの分析と、表示できない分析の一覧。
- `frontend/src/tabs/RouteTableScreen.tsx`：路線の表。
- `frontend/src/components/scope/ScopeBar.tsx` と `frontend/src/api/scope.ts`：スコープバーと URL のスコープ。
- `frontend/src/routes/destinations.ts`：各レポートを載せる画面、`reportHref`、路線の表の並べ替え。
- `api/routers/reports.py` と `pipeline/reports/`：エンドポイントとその計算。

## テスト

- バックエンド：`tests/api/test_reports.py`、`tests/api/test_forecast_heatmap.py`、`tests/api/test_forecast_overview_endpoint.py`、`tests/unit/test_dwell_run.py`、`tests/unit/test_definition_meta.py`、`tests/unit/test_council_report.py`、`tests/pipeline/test_analyze.py` の `agg_route_daily_dwell_run` のケース。
- フロントエンド：`frontend/src/routes/destinations.test.ts`（どのレポートの種類にも置き場がちょうど1つあること）、`frontend/src/tabs/destinationTabs.test.tsx` と `RoutesIndex.test.tsx`（どの画面がどの種類を載せるか）、`CompareBars`、`HeatSurface`、`RouteForecastSection`、`ReportTable` のそばにあるテスト。
- 手で確かめるときは、事業者のデータを読み込んで分析し（`make fetch-ingest`、続けて `make analyze`）、`make serve` と `make frontend-dev` を実行して、時間、要因、比較、路線を開きます。

## i18n

- フロントエンドの文言は、`frontend/src/i18n/locales/{ja,en}.json` の `reports.*` にあり、ほかに `forecast.*` と `time_bands.*` を使います。レールのラベルは `nav.routes`、`nav.time`、`nav.why`、`nav.compare` です。
- CSV の列の見出しは `_REPORT_CSV_COLUMNS` にある日本語で、`_LOCALES` は通りません。レポートの列が変わったら、この表を直してください。
- CSV のクレジットは UI の言語に従います（[定義の刻印](#定義の刻印)を参照）。
