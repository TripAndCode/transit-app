# 分析タブ（Analysis）

[English](analysis-tab.md) | 日本語

情報量の多い、デスクトップ向けのレポート画面です。実行のたびに集計する各レポート（トレンド、系統別遅延の一覧、平日と土日祝の比較、滞留と走行の内訳、協議会向けの要約、遅延の記録（参考））と、系統別の予測の節を備えます。どれも共有の期間・曜日・時間帯・ダイヤ・系統の絞り込みで範囲が決まります。ただし予測は系統だけを読みます。系統を順位づける「路線」の表は別の画面ですが、同じスコープと同じ条件バーを使います。

## 開き方

- 3 つのレールの行き先が受け持ちます。時間は、受け持つレポートの種類を AnalysisTab に渡します（`frontend/src/routes/destinations.ts` の `TIME_REPORT_TYPES`）。要因と「比較」は、それぞれレポートを 1 つだけ持ち、`SingleReportScreen` で全幅に描画します。レポート行はなく、リンクが `report` に何を持っていても同じです（`WHY_REPORT`、`COMPARE_REPORT`）。
  - 時間（`/agencies/:agencyId/time`、`frontend/src/tabs/TimeTab.tsx`）— `trend`、`route_delay`、`route_forecast`。`route_delay` は `service` に結び付いた自前のダイヤのチップ（すべて、平日、土日祝）を持ちます。スコープバーのダイヤの選択肢は、暦にその区分がある事業者にしか土日祝を出さないからです。バーで土曜か日祝を選んでいるときは、どのチップにも印が付きません。廃止した `dow_weekday`/`dow_weekend` の一覧へのリンクは、`dow` を外して、そのダイヤの `route_delay` を開きます（`frontend/src/routes/retiredReports.ts`）。
  - 要因（`/agencies/:agencyId/why`、`frontend/src/tabs/WhyTab.tsx`）— `by` が `segments` 以外のとき `dwell_run`。横に雨（`WeatherDelayPanel`）と長い間隔（`HeadwayQualityPanel`）のパネルが並びます。3 つは `WhyAnalyses`（`frontend/src/components/analysis/WhyAnalyses.tsx`）が描きます。見せるものがあるものを先に全体表示し、見せられないものは、空のカードにせず、末尾の「表示できない分析」の一覧に 1 度だけ、状態のチップと原因を述べる文（`components/analysis/notShown.ts`）を添えて並べます。
  - 「比較」。レールでは「比較」（`/agencies/:agencyId/compare`、`frontend/src/tabs/CompareTab.tsx`）で、`by` が `agencies`、`supply`、`transfers` 以外のとき（既定は `periods`）— `compare_ranking`。

  これらの画面のほかのビュー（要因の `by=segments` の遅い区間、「比較」の事業者の一覧・計画した出発の地図・乗換の一覧、路線の画面の管理者向けの系統別の成績表）は、AnalysisTab の画面ではありません。事業者の一覧は `docs/features/network-tab.md`、成績表は `docs/features/route-report-card.md` が扱います。

  レポートも、書き出し向けの種類 `council_summary` と `delay_certificate` を載せます（`/agencies/:agencyId/reports?doc=council` または `?doc=certificate`。`docs/features/reports-tab.md` を参照）。
- 路線（`/agencies/:agencyId/routes`、`frontend/src/tabs/RoutesIndex.tsx`）は AnalysisTab の画面ではありません。`frontend/src/tabs/RouteTableScreen.tsx` が、すべての系統を 1 つの表（`route_table` レポート）に並べ、読者が選んだ数値で並べ替えます。下の「路線の表」を参照してください。
- リダイレクトはクエリ文字列を保ちます。`/agencies/:agencyId/analysis/:reportType` と `/agencies/:agencyId/reports/:reportType` は、レポートの種類の部分を、それを載せる画面へ送ります（時間では `report=<type>`、要因では `by=dwell_run`、「比較」では `by=periods`、`ranking`、`ranking_best`、`on_time`、`worst_5min` では、その一覧が並んでいた順に並べた路線の表、レポートでは `doc=council` / `doc=certificate` を付けます）。名前のある `analysis/` の部分は、それぞれの画面へ行きます。`when` は時間、`why` は要因、`rider` は `routes?sort=on_time`、`compare` は `compare?by=periods`（`mode=agencies` のときは `by=agencies`）、`overview` と `predict` は概況、`where` は `docs/features/route-analysis-tab.md` のとおりです。ほかの `analysis/` や `reports/` の部分は概況へ行きます。`/agencies/:agencyId/forecast` は `time?report=route_forecast` へ行きます（`frontend/src/routes/legacyRedirects.tsx`。`destinations.ts` の `reportHref` 経由）。これらを外す期日は、そのファイルの `LEGACY_REDIRECTS_REMOVE_AFTER` です。期日を過ぎると、定期実行の `nightly-extended` ワークフローが失敗します。
- 入口は、レールの時間、要因、「比較」、コマンドパレットのレポート項目（`reportHref` 経由。種類を載せる画面を開きます）、概況、レポートの期間のまとめ、調査ノートのカードにあるリンクです。リンクはそれぞれスコープを引き継ぎます（「問いごとの置き場」を参照）。
- 最上位のコンポーネント: `frontend/src/tabs/AnalysisTab.tsx`。`reportTypes` と任意の `defaultReport` を受け取り、選択中のレポートを `report` 検索パラメータから読みます。パラメータの種類をその画面が載せていればそれを、載せていなければ、`defaultReport` をその画面が載せていればそれを、それもなければ画面の最初の種類を選びます。レポート行と、選ばれたレポートの本体を組み立てます。`SingleReportScreen`（同じファイル）は、行なしで 1 つのレポートの本体を描画します。

ユーザーに見えるもの、できること:

- **スコープバー** — `frontend/src/components/scope/ScopeBar.tsx`（下の「スコープ」を参照）。開いているレポートの `scope_applied` が使わなかった条件は、既定値と異なる場合に灰色で表示されます。
- **レポート行**（レポートの上。複数のレポートを持つ画面、つまり時間とレポートの各ドキュメントだけ。要因と「比較」にはありません）— セグメント化した操作 1 つ（`frontend/src/components/ui/Segmented.tsx`）で、その画面が持つレポートの種類ごとに 1 つ選択肢があります。選ぶと、絞り込みのクエリ文字列を保ったまま、現在の URL に `report={reportType}` を設定します。開いているレポートの 1 行の説明が、行のサブタイトルです。`?` のヒントアイコン（`frontend/src/components/InsightHint.tsx`）が、各種類の意味を説明します。レールは画面だけを並べるので、時間でレポートを切り替える場所はこの行だけです。
- **レポートの本体**（レポート行の下。全幅）— ほとんどの種類では、`frontend/src/components/ReportTable.tsx` が行を描画し、レポートの見出しに CSV ダウンロードのリンクが付きます。結果が空のときは、有効な絞り込みを名指しする `EmptyState` を表示し、`frontend/src/components/emptyStateRecoveries.ts` の回復操作を、当てはまるものだけ添えます。系統の絞り込みを外す、運行種別をすべてに戻す、最新のデータへ移る、です。`route_delay` は、`RouteDelayGroups`（`frontend/src/components/analysis/RouteDelayGroups.tsx`。まとめ方は `routeDelayGrouping.ts`）で行を遅延の配色の段に畳みます。最も軽い 2 段は 1 つにまとめ、5 分以上、3.5〜5 分、2.5〜3.5 分、2.5 分未満の 4 つです。各系統は、表示どおりの平均（小数 1 桁）で判定します。畳みはそれぞれ `<details>` で、見出しは、その段、含む系統の数、最も遅い系統とその平均を示します。系統のない段は出さず、開くのは最も遅い段だけです。閉じた畳みは、開くまで行を描きません。畳みは `ReportTable` の行数の上限なしで自分の切れ目を描くためです。畳みは、並べ替えた 1 つの `ReportTable` の一覧の切れ目なので、順位は畳みをまたいで続きます。一覧はレポートとスコープをキーにするので、ダイヤのチップやほかのスコープを変えると畳み直します。同じ名前の系統は `useRouteNames` が、走る場所と系統 ID を添えて見分けます。管理者には、`trend` と `route_forecast` 以外で行のあるレポートの下に、折りたたまれた生の行の `<details>` も表示します。レスポンスの文章の要約を示します。`trend` は、レポート名の代わりに答えで始まります。`TrendAnswerHeading`（`frontend/src/components/analysis/TrendAnswerHeading.tsx`）が、平均遅延の最も大きい曜日と時間帯（`dow_band.worst`。低信頼の区分はすでに除かれています）、その平均、まとめた日数と観測数を示します（`frontend/src/components/charts/trendAnswer.ts`。サーバーがまとめるのと同じ時間ごとのセルを数えます）。`worst` がないとき、または期間が1日のときは、見出しはレポート名のままです。期間の行と定義は、見出しの下から熱の面の下へ移り、グラフのもとになった日数と観測数と並びます。続いて `trend` は `TrendBlock`（`AnalysisTab.tsx` の中で定義）を描画します。曜日×時間の熱の面に「時刻別」と「時間帯別」の断面を添えたもの（`frontend/src/components/charts/HeatSurface.tsx`。その帯は、予測グリッドの列と同じく `time_band` 絞り込み自身の 7 つです。`pipeline/reports/forecast.py` の `BANDS` は `api/range.py` の `TIME_BAND_RANGES` から作られ、`frontend/src/api/timeBands.ts` が時間をそのまま写します）、期間の注記（[annotations.ja.md](annotations.ja.md)）を載せた日ごとの折れ線グラフ（`frontend/src/components/charts/DailyChart.tsx`）、時間ごとのヒートマップ（`frontend/src/components/charts/HourlyHeatmap.tsx`）です。`dwell_run` は代わりに `WhyAnalyses` を描画し、その `DwellRunBlock` が、既存の遅延ヒストグラムとは別に、`arr_delay`（`ingest_strategy == 'static_join'` のフィードだけが持ちます）と `dep_delay` を分けて内訳にします。各系統を 100% の棒 1 本で描き、滞留と走行の平均の合計に対する滞留の割合を先頭に置き、その割合の順に並べます（同じ割合は系統コードの順、割合のない系統は最後。フロントエンドで並べます）。秒数と件数はホバーのツールチップに出し、表は「グラフ」「表」の切り替えの先にあります。フィードは、停留所の到着と出発を別々のポーリングで伝え、便の最後の停留所は到着だけで伝えます。そこで analyze は、停留所の訪問（便、運行日、停留所）ごとに両者を `pipeline/db.py` の `build_stop_visits_ch_sql` で組にし、それぞれ同じ遅延の丸めのもとで、自分の種類の最新の妥当な読み取りを使います。滞留には訪問の両側が必要で、数えるのは、到着のあとにフィードが報告した出発だけです。訪問の最新の妥当な出発のポーリングが、最初の妥当な到着のポーリング以降にあることが条件です（ポーリングは取得時刻、次にファイル名の順。ビルダーの `dep_observed`）。出発のポーリングがすべて到着より前にある訪問は、バスが着いた時点でまだ残っていた予測にすぎず、その訪問に滞留の観測を残しません。走行時間には、この訪問の到着と前の訪問の出発が必要です。その出発がどう報告されたものでも構わないので、終点にも走行時間が付きます。滞留も走行も観測のない系統は除きます。対象に系統があるのにそのすべてが除かれたときは、ペイロードは `available` のまま `no_paired_samples` を示し、見せられない一覧は、別の絞り込みを勧めずにそれを述べます（対象が空なら理由は付かず、絞り込み自身の空の状態になります）。事業者の到着データが信頼できないとき（`available: false`）、内訳は、ペイロードが示す理由（`unavailable_reason`。`pipeline.strategies.static_join.coverage_gap` から）とともに、見せられない一覧に入ります。理由は `feed_unsupported`（取り込みの方式がそのフィールドを持てない）、`probe_refuted`（実運用の確認で欠けているとわかった）、`probe_expired`（確認が期限切れ、または一部だけで、毎日の再確認を待っている）、`never_probed` で、最後の確認の JST の日が `last_checked` に入ります。誤解を招くゼロとして描くことはありません。内訳は時刻を持たないので、要因の画面は常に全日を求め（`components/analysis/wholeDay.ts` の `wholeDay`）、そのスコープバーは、ほかの画面のためにスコープが何を持っていても、時間帯を全日に固定して示し、行の下に理由を述べます。確認の状態そのもの（状態のチップと確認日）を見せるのは管理者だけです。読者には「表示できません」と中立の 1 行を示し、`feed_unsupported` と `probe_refuted` は日付なしでフィードの事実として述べます。
- 要因の雨のパネルは、`GET /api/config` が `weather_enabled` を報告している間だけマウントされます。応答が来るまで、またはフラグが切れている間は、マウントも取得もしません。
- `/headway_quality` も同じ `unavailable_reason` / `last_checked` を返します。対象期間に有効な時刻表のどれも、どの系統も高頻度と分類しないときは、`no_high_frequency_routes` を、どの配信の確認の理由より先に示します。分類は、各時刻表が現在の版で保つもの（`route_headway_by_content.is_high_frequency`、`pipeline.headways.is_high_frequency`）で、それが不明なときは読み込み済みの時刻表を当て、分類を保つ前に記録された時刻表も含めます。各日は、その日に有効な時刻表で判定し、その時刻表のカレンダーがその日に走らせるすべてのサービスを対象とします。判定できなかった日は数えます。`days_timetable_not_kept`（時刻表のカレンダーまたはダイヤが保存されていないため除いた日）と `days_scheduled_wait_not_kept`（まとめには入れたが、その時刻表が予定の待ち時間を保存していないため、まとめた系統に余分な待ちを示せない日）です。パネルは、それぞれの数を表の上に述べます。`route_forecast` は代わりに `frontend/src/components/RouteForecastSection.tsx` を描画します（事業者全体の着地ビュー。共有の絞り込みで系統がちょうど 1 つ選ばれているときは、系統ごとの詳細ビュー。ファイル冒頭のコメントを参照）。`compare_ranking` は、レポート名の代わりに答えで始まります。`CompareAnswerHeading`（`frontend/src/components/analysis/CompareAnswer.tsx`）が、一覧の系統について、平均遅延の大きいほうの日の種類とその差（2 つが同じ表示のときは「平均遅延に差はありません」）、両方の平均、それぞれの側のもとになった日数と観測数を示します。これらの数値はレスポンスの `compare_summary` です。どちらの側の平均も、一覧が残す系統の平均を、各系統の 2 つの日の種類を合わせた観測数で重み付けして平均したものです。系統はどちらの側でも同じ重みなので、全体の差は各系統の差の重み付き平均になります（`pipeline.reports.rankings.summarize_compare`）。CSV には付かず、付かないときは見出しはレポート名のままです。一覧の上では、`CompareBreakdown` が、表示する数値で見て各日の種類のほうが遅い系統と差のない系統の数を平文で数え、どれかの系統の表示する差が全体の差より大きいときは、一覧へつなぐ 1 行を添えます。一覧は `frontend/src/components/charts/CompareBars.tsx` で、自分の見出し（「平日と土日祝の差が大きい系統」「差の大きい順」）の下にあります。系統ごとのダンベルを、分の軸 1 本の上に 1 つずつ置き、円（系列 1）が平日の平均、ひし形（系列 2）が土日祝の平均で、細い線が両者を結ぶので、色だけでなく形でも見分けられます。凡例（本文サイズ、2 つのマーク）と軸は行の上にあります。系統は、表示する差の大きい順に並び、差は行の端に 1 つのコンパクトな数値で示します（「+3.0分 平日」のように、遅い側を名指しし、中立の墨色で。2 つが同じ表示のときは「差なし」）。上位 10 件を並べ、残りは「ほか○系統」の裏に畳みます。行にホバーまたはフォーカスすると、両方の平均と、それぞれの根拠の観測数を示します（`compare_ranking` の行は、5 つの数値のあとに `weekday_samples` と `weekend_samples` を持ちます。CSV は 5 列のままです）。どちらかの側が `FEW_DATA_MIN_SAMPLES` 件未満の観測にもとづく行には、データ少の印が付きます。軸は 0 から始まり、早く走る系統があるときだけ 0 より下へ伸びます。2 つの系列の色は `global.css` の `--series-1` と `--series-2` で、遅延の配色とアクセント色から離した、順序の固定されたカテゴリの対です。画面は API の最大の長さを求めるので、比べた一覧の全体に順位が付きます。
- 約 640px 以下（`MOBILE_BREAKPOINT_PX`、`frontend/src/hooks/useMediaQuery.ts`）では、レポート行が 2 列に折り返します。それ以外は、設計上デスクトップ向けのままです。レポート行は印刷に含めません。

## 問いごとの置き場

4 つの問いは、それぞれ 1 つの画面で全体を描きます。それ以外の場所では、短い形にして、その画面へのリンクを付けます。リンクは `reportHref` で、短い形を数えたスコープから作るので、行き先は同じ数値で開きます。

| 問い | 置き場 | そこへリンクする短い形 |
|---|---|---|
| どの系統が最悪か | 「路線」の表（`route_table`） | 概況の確認が必要な系統（表の先頭の行そのもの。`RoutesPreview`）、レポートの期間のまとめの一覧、調査ノートのランキングと定時のカード |
| 平日と土日祝の違い | 「比較」（`compare_ranking`） | 概況の日種別の数値、調査ノートの平日・休日のカード（`dimension=dow` の `compare_segments`） |
| どの曜日・時間帯か | 時間の `trend`（曜日×時間の面と時間ごとのヒートマップ） | 概況の最も混む時間のカードとファクトの行 |
| 推移 | 時間の `trend`（日ごとのグラフ） | 概況のスパークライン、レポートの期間のまとめのグラフ、調査ノートの推移のカード |

別の問いに答えるので、あえて残しているもの:

- 時間の `route_delay` は、1 度に 1 つのダイヤで系統を並べます（「平日に最悪の系統はどれか」）。`compare_ranking` は両側で十分に観測された系統だけを残すので、この一覧はその写しではありません。
- 系統別の予測の、曜日×時間帯のグリッドは、過去のすべての週をまとめて、これから来る日々の予測にします。スコープの期間ではありません。
- ライブの時間ごとの平均遅延は、今日の 1 台の便のものです。
- 概況の遅延の集中度は、系統を期間の遅延の合計に占める割合で並べます。「路線」の表の並べ替えには、それがありません。
- レポートの期間のまとめは、グラフと 10 行の一覧を残します。印刷できる期間のドキュメントだからです。どちらも置き場へリンクします。
- 調査ノートのカードは、保存したスレッドの中の答えのままで、それぞれ置き場へリンクします。1 系統のカードは、代わりにその系統のページへリンクします（`ask-tab.md` ▸ 「質問の置き場へのリンク」）。1 系統の日種別ごとの内訳（`dimension=service_type` の `compare_segments`）には置き場がなく、リンクもありません。

短い形があえて持たないもの:

- 概況のプレビューにある、各系統の直前の窓からの変化。変化の大きい系統は movers が引き続き示します。
- プレビューの横の、中程度と軽度の帯の件数。ヒーローは、平均で 5 分以上遅れた系統の数を残します。
- 概況の時間のグラフが開いていた、ある 1 時間の系統。「路線」の表には 1 時間だけに絞るスコープがありません。時間帯を選ぶと、その時間の周りの帯に絞れます。

## 路線の表

`RouteTableScreen` は、スコープの範囲で系統ごとに 1 行を求めて `GET /api/{agency_id}/reports/route_table` を呼びます。

- **列。** 平均遅延、定時率、5 分を超えて遅れた出発の割合と件数、観測数。早発の割合は「統計を表示」の下で加わります。定時のセルは、95% 区間が ±5 ポイントより広いとき「誤差大」のバッジを付けます。早発の割合は、定義の `early_departure_sec` より早く出た出発を数えます。窓の早発の許容幅（既定は 1 分。早発をすべて定時に数えるときも 1 分）です。見出しと表の下の注記がそのしきい値を述べます。並べ替えには使えません。
- **統計は求めに応じて。** 観測数は、行の数値についての統計なので、読者が「統計を表示」にチェックを入れている間だけ表示します（`frontend/src/components/analysis/StatisticsToggle.tsx`）。ブラウザごとの設定 1 つ（`frontend/src/api/statisticsPref.ts`。localStorage の `transit.showStatistics`、既定はオフ）が、次の表だけを動かします。
  - `stat` と印を付けた `ReportTable` の列。「路線」の表の観測数と早発の割合、系統別遅延の一覧の中央値と 90 パーセンタイルです（切り替えを出すかどうかは `hasStatisticsColumns` が決めます）。系統別遅延の一覧は観測数を出したままにします。そこでの平均は、どれだけのデータにもとづくかと合わせて読むものだからです。
  - 要因の滞留と走行の中央値、90 パーセンタイル、件数、雨と乾いた日の件数。
  - 間隔の質のばらつき（CoV）と間隔の件数。路線と要因。
  - 期間のまとめの件数。

  共有されたスナップショットは、設定にかかわらずこれらを出しません。系統のページの停留所の横棒、事業者の一覧の区間と観測数、調査ノート、協議会向けレポートは件数をそのまま出します。一覧の件数は公平性の関門の根拠で、協議会向けレポートは成果物だからです。

  件数を隠してよいのは、それが修飾する数値が、観測が薄いときのデータ少の印（`frontend/src/components/FewDataMark.tsx`）を持つ間だけです。「路線」の表は、レスポンスが返す下限（`reliable_min_samples`）を使います。系統別遅延の一覧、滞留と走行、間隔の質は下限を示さないので、`FEW_DATA_MIN_SAMPLES` を使います。`RANKING_MIN_SAMPLES` のフロントエンドの対で、テストがサーバーと結び付けています。件数を隠している間は、件数 1 つが数値 1 つに印を付けます。`ReportTable` では並べ替えた数値（なければ最初の数値）、滞留と走行ではそれぞれの平均を自分の件数で、間隔の質では余分な待ちです。欠けた数値（「—」）には印を付けません。「誤差大」のバッジは定時のセルに残り、雨と乾いた日の比較は低信頼のバッジを残します。CSV の書き出しは画面ではなく行から作るので、すべての列を保ちます。ブラウザの印刷は画面に出ているものを出し、切り替えは出ません。
- **並べ替え。** `sort` が数値を選びます。`avg`、`on_time`、`late5_share`、`late5_count` です。注意が要る系統が先に来ます。`order=best` で順序を逆にします。並べ替えた列だけが棒と太字を持ち、その見出しは `aria-sort` を持ち、スマートフォンではカードの先頭に出ます。
- **以前の一覧のリンク。** 表が置き換えた系統の一覧のどれかを指す `report`（または `sort`）は、その一覧と同じ並びで表を開きます。
  - `ranking` → `avg`
  - `ranking_best` → `avg` と `order=best`
  - `on_time` → `on_time`
  - `worst_5min` → `late5_count`

  これは `frontend/src/routes/destinations.ts` の `routeTableView` が決めます。`report` が `sort` に優先します。`order` が表の向きを変えるのは、表の並べ替え、または定時の一覧（並びを選べた唯一の以前の一覧）のそばだけです。ほかの一覧のそばでは、その一覧の残りなので無視します。並べ替え、順序、切り替えを変えると `sort`/`order` を書き、`report` を落とします。`reportHref` は、その 4 つのレポートの種類（コマンドパレットのレポート項目）を同じように表へ送ります。
- **ラベルは行に従う。** レスポンスは自分の `sort` と `order` を述べます。別の並べ替えを読み込んでいる間、表は前の行を表示し続け、並べ替えの印と棒は、その行が並んでいる列に残ります。
- **どの並べ替えでも母集団は 1 つ。** 観測が `RANKING_MIN_SAMPLES` 回未満の系統は、並べ替えにかかわらず、`sparse=1`（`include_sparse`）がない限り除きます。廃止された系統コードと遅延がゼロの系統は、`retired=1` / `zero_delay=1` がない限り除きます。
- **件数。** `retired_rows` / `zero_delay_rows` は、表が順位づけるすべての系統について数えます。表示した先頭部分ではないので、並べ替えや長さを変えても同じです。表の上の行が、それぞれの理由で何件除いたかを述べます。`rows_total` は、現在の切り替えのもとで表が順位づける件数です。画面は API の最大（`REPORT_ROWS_MAX`）を求め、それを 20 系統ずつのページに分けます。順位はページをまたいで続きます。ページ送りの「{{count}}系統をすべて表示」は、持っているすべての系統を 1 つの表に並べます。条件を満たす系統が持っている数より多いときは、ページ送りは順位を `rows_total` に対して数え、その「すべて表示」は代わりに持っている上位を名指しします（「上位{{count}}系統を表示」）。エクスポートのメニューの CSV とブックは、どのページを開いていてもすべての系統を載せ、棒の長さはどのページでも表全体に対して測ります。並べ替え、絞り込み、窓を変えると 1 ページ目から開きます。
- **文脈。** 見出しの下の 1 行が、窓（「30日間（…）の集計です。」）と、それ未満の系統には順位を付けない観測数の下限を述べます。窓を名指しすることで、数値が概況の画面の短い窓のものと取り違えられないようにします。表は操作のすぐ後に来て、定義の開閉（「集計のしかた」）が参照用の凡例を持ちます。表の下には、定時の定義（読者の呼び名で呼んだプリセット。既定は「定時（業界標準） = 遅れ5分以内、早発1分以内。」）と、「5分超」が何を数えるかがあります。`HeadwayQualityPanel` は定時の並べ替えのときに続きます。
- **過去の基準。** `route_table` と `on_time` のレスポンスは `reference` を持ちます。一覧にある系統それぞれの、期間の前日までの 90 日間の、同じスコープ・同じ定時の窓での定時率と平均遅延です（`pipeline/reports/route_table.py` の `compute_route_references`）。数値は `compute_route_table` 自身が、観測 1 件を下限としてその窓で求めたものなので、各系統は、その日々について表が出すとおりに読めます。すべての系統分を 1 回の集計の読み取りで求め、表と同じようにキャッシュします。窓のもとでマージしたヒストグラムだけが答えられるときは、その読み取りが 90 日分のヒストグラムをマージし、同じスコープと窓について、表と定時の一覧の両方のために 1 回だけ行います。レスポンスは、一覧にある系統だけを名指しし、窓で一度も観測されなかった一覧の系統は `no_data` です。
  - 見送りの規則は概況のものです（`pipeline/reports/reference.py`。`overview-tab.md` ▸ 「過去 90 日の基準」）。選んだ日の 5 分の 4 未満しかデータがない（`insufficient_days`。事業者のフィードで判定するので、すべての系統を見送ります）、系統の観測が 100 件未満（`insufficient_samples`）、まったくない（`no_data`）です。どの行も系統なので、時間帯の指定は、常に概況が読めない「時間帯と系統」の組み合わせです。`not_aggregated` で、ヒストグラムの両端のバケットにかかる定時の境界も同じです。どちらも何かを読む前に決まります。レスポンス全体の `reason` と `samples` は、スコープの観測をまとめて判定します。そこに理由があれば、すべての系統を見送ります。
  - 定時のセルは、中立のチップ「改善」「ほぼ同じ」「悪化」のどれかを付けます（`frontend/src/components/analysis/routeReferenceText.ts` の `onTimeReferenceMark`）。基準の定時率はツールチップに入ります。「集計のしかた」の開閉の中の 1 行が、チップが何と比べるか、または、どの系統も比べない理由を述べ、規則を説明する ⓘ が横にあります。ツールチップ付きのチップは、「誤差大」のバッジと同じく行に言葉を足さず、数値の前に置かれるので、列の数値は最後の文字でそろったままです。規則と窓は、行ごとではなく、その開閉に 1 度だけ述べます。基準のない系統にはチップがありません。
  - 判定は、ポイントの固定の許容幅です（`frontend/src/components/overview/storySentence.ts` の `onTimeReferenceJudgement`）。1 ポイント未満（`FLAT_MAX_DELTA_PP`）の変化は「ほぼ同じ」、率が高いほど良いとします。率はすでに割合なので、概況の数値に対する割合の境界（`FLAT_MAX_DELTA_PCT`）では、80% の系統が 4 ポイント動くまで変化と読まれません。
  - CSV は、基準の率と、基準がないときはその理由を、最後の 2 列に加えます。窓は最初の列の見出しに示します。
- **目標。** `PerformanceStandardPanel` は、どの並べ替えでも表に続き、系統のページはその系統だけについて表示します。`GET /api/{agency_id}/performance_standards` が表示する目標を返すまで、何も描画しません。`on_time_pct` の目標は、その系統について「路線」の表の定時の数値（100 観測の下限での `compute_route_table`、`RANKING_MIN_SAMPLES`）で判定します。ページのスコープから系統の絞り込みを除いたもののもと、`late`/`early`（または `preset`）で求めます。系統のページは `route` を送るので、API はその系統の目標を返し、その系統だけの数値を読みます。パネルは、レスポンスの `on_time_definition` から定義を述べ、レポートのものと同じく刻印を付け、各数値に「基準を満たす」または「基準に届かない」を付けます。
  - 下限に届かない系統、またはフィードが常に遅延ゼロを報告する系統は判定しません。その行の `not_judged` が理由を述べ、前者では系統の観測数と下限を添え、パネルは判定の代わりにそれを書きます。
  - 系統のページ自身の定時の数値は `on_time` の一覧から来て、21 観測から系統を示します。21 から 99 のあいだ、ページは、その下のパネルが判定しないと説明する率を示します。
  - `service_delivered_pct` の目標は、ページの日付についての系統自身の運行率（`pipeline/reports/service_delivered.py` の `compute_service_delivered_by_route`）で、`vehicle_km_delivered_pct` の目標は、時刻表に系統の形状があるときの同じ率で判定します。どちらもページのほかの絞り込みには従わず、パネルは表の下でそう述べます。系統を判定するのは、事業者自身の率があり、日付の計画日のすべてに系統ごとの計画が保存されていて、系統に 100 以上の計画便と 100 の観測があり、かつ、その系統だけ遅延ゼロを報告するフィードではないときだけです（`pipeline/reports/performance_standard.py` の `delivered_reading`）。その行の `not_judged` が、どれが満たされなかったかを述べ、2 つの下限には件数と下限を添えます。
- **色。** 遅延の棒の色と長さは、セルが示す数値を 10 分の 1 に丸めたものから決めるので、同じ数値を示す 2 行は同じ色になります。ほかの遅延の表が描く、重い遅延の点は付けません。

## スコープ

分析の画面はすべて、URL にある 1 つの共有スコープを `frontend/src/api/scope.ts`（`useScope`、`parseScope`、`scopeToQueryString`、`applyScopePatch`）で読み書きします。バックエンドは、同じパラメータを `api/range.py` の `clamp_range_ctx` で検証します。例外は `late`/`early` で、これは受け取るエンドポイントが、それぞれ範囲つきのクエリパラメータとして自分で宣言します。

| パラメータ | 値 |
|---|---|
| `from`, `to` | ISO 日付 |
| `dow` | `all`、`weekday`、`weekend`、または `mon`…`sun` のカンマ区切りの一覧 |
| `time_band` | 7 つの時間帯、または `all` |
| `hour` | `0`–`23`、または両端を含む範囲 `a-b` |
| `service` | `all`、`平日`、`土曜`、`日祝`、`土日祝` |
| `routes` | カンマ区切りの一覧。最大 100 件 |
| `stop` | GTFS の `stop_id` |
| `dir` | `0` または `1`（`direction_id`） |
| `late`, `early` | 定時の許容幅（秒）。`0`–`3600`。`early` は `any`（早発をすべて定時扱い）も取れます |

両側が共有する規則:

- **`dow` が正規形です。** 一覧は重複を除き、月曜始まりの順に並べます。従来のグループと完全に一致する一覧は、そのグループになります。`mon,…,fri` は `weekday`、`sat,sun` は `weekend`、7 日すべては `all` です。
- **`hour` は `time_band` を排他します。** ブラウザでは `hour` が優先され、`time_band` は落ちます。リクエストが両方を持つと、API は 422 を返します。
- **`service` は行ではなく日付を選びます。** 値は、事業者自身のカレンダー（`pipeline/day_types.py`）が日付に当てるダイヤであり、観測の生の `service_type` ではありません。これはフィード自身の `service_id` で、空のことも多いからです。`api/range.py` の `resolve_service_dates` が、リクエストごとに 1 度、窓の日付へ変換し、すべてのクエリがその日付で絞ります。`土日祝` は、土日祝のすべての日付を選びます。平日 / 土日祝に分かれた事業者では、`土曜` と `日祝` はそれぞれ土日祝の日付を選ぶので、事業者をまたいで共有したリンクが空になることはありません。スコープの操作は、各事業者自身の区分を示し、そのような値は、解決先の区分として表示します。
- **無効な値。** ページの URL にある無効な値は、API に届かず、その条件の既定値に戻ります。API 自身は、どのスコープのフィールドでも、無効な値に 422 を返します。
- **未知のパラメータは残ります。** `scope.ts` は自分のパラメータだけを書くので、画面ごとのパラメータ（`report`、`sort`、`by`、`doc`、`sub_tab`、系統のドシエの `compare=1`（1 週間前の重ね表示））は、スコープを変えても残ります。事業者を切り替えると、行き先と `by`、`doc` を保ちます（`destinations.ts` の `agencySwitchHref`）。
- **画面ごとに自分のスコープを持ちます。** レール、スマートフォンのタブバー、「その他」のシート、パレットは、離れる画面のスコープではなく、その画面が事業者について最後に示したスコープで画面を開きます（`frontend/src/api/screenScope.ts`）。記録は sessionStorage にあるので、新しいタブはどの画面も既定値で開きます。記録するのは URL が明示するパラメータだけなので、既定の期間は進み続けます。現在のスコープを別の場所へ運ぶのが役目のリンク（保存したビュー）は、自分でクエリを作ります。新しく訪れたときの最後の絞り込みの復元（`filterPersistence.ts`）も、画面ごとに同じように管理します。

これらの画面の裏にあるエンドポイントは、どれも `scope_applied` を返します。`api/scope_applied.py` の `SCOPE_FIELDS` のフィールドごとに真偽値が 1 つあり、そのレスポンスがそのフィールドを反映したかを示します。

- **宣言される場所。** 反映する集合は、各エンドポイントのそばにあります。レポートごとの集合は `api/routers/reports.py` の `_REPORT_HONOURS` で、パネルのエンドポイントの集合はそのそばに並びます。概況、事業者の一覧、地図は、それぞれ自分のルーターで宣言します。
- **`late`/`early`。** 定時の許容幅で、`on_time`、`route_table` の定時の列、`council_summary` が適用します。`early` は、それらの早発の割合のしきい値も動かします。省いたほうは、既定のプリセット（`pipeline/reports/rankings.py` の `DEFAULT_PRESET`。フロントエンドの `frontend/src/api/onTimeDefault.json` が写します）のものになります。`standard_m1_p5` で、早発 60 秒まで、遅れ 300 秒までです。`early=any` は早発をすべて数えるので、`early=any&late=60` は `legacy_60s` の窓で、`preset=legacy_60s` も同じです。どちらか一方だけを名指しするリンクや保存したビューは、もう一方に既定値を得ます。それ以外では無視し、`false` と報告します。`worst_5min` も含みます。その 5 分超のしきい値は、自分の `late_tolerance_sec` のままです。`route_table` の 5 分超の割合と件数も、その固定のしきい値を保ちます。スコープのまとめは `early` を `true` と報告します。そのエンドポイントの許容幅の曲線を区切るからです。
- **分かれる数値。** `council_summary` は `delivered_scope_applied` も答えます（ほかのレポートでは null）。計画・実行・運行率の数値とデータ品質の注記は、事業者ごとの集計から来て、`from`/`to` だけを反映します。もっと狭い絞り込みのもとでは、見出し、脚注、CSV の前書き、計画便数のタイルのラベルが、それらを事業者全体のものと明示します。
- **まだ反映しないもの。** `hour`、`stop`、`dir` は受け付けて検証しますが、どのエンドポイントも反映しません。系統の出発を日付と時間で保つ集計がなく、`direction_id` を持つ集計もないからです。

### スコープバー

スコープバー（`frontend/src/components/scope/ScopeBar.tsx`）は、アプリで唯一の絞り込みのコンポーネントです。概況、路線、時間、要因、「比較」、レポートの期間のまとめは、内容の上にスコープを、ラベル付きの条件の並びとして示します。各条件は小さなラベルと、値を持つボタンで、たとえば `期間 [9/1〜9/28 28日] 曜日 [すべて] 時間帯 [全日] 系統 [すべて]` です。順序は、期間、曜日、ダイヤ、時間、系統、停留所、方向、定時の許容幅、早発の許容幅です。絞り込みのあるほかの画面も、同じバーと操作を使います。

| 画面 | スコープ | 使う条件 | 保存したビュー / ピン留め |
|---|---|---|---|
| 系統のページ | URL のもの。ページの系統がその系統の基準で、変更済みとは印されず、リセットもされません | どの節が使ったものでも（停留所の遅延、サマリーのカードの定時の一覧、成績の目標を `mergeScopeApplied` で合わせます） | あり。メニューの最後に「マイ系統にピン留め」 |
| ライブ | URL のもの。系統を変えると、地図の選択も外れます | `LIVE_SCOPE_APPLIED`（`tabs/map/liveScope.ts`）: 系統と定時の窓 | なし |
| 「比較」 ▸ 事業者 | URL のもの | エンドポイントの `scope_applied`。答えるまでは `BOARD_SCOPE_APPLIED`（期間だけ） | なし |
| 停留所（全事業者） | URL のもの。どの事業者にも属しません。曜日の操作は日種別（`day_type`、`pages/places/placeDays.ts`）を読み書きし、共有の `dow` には触れません | 期間と、時刻表の曜日区分としての曜日 | なし |
| 路線軸（全事業者） | URL のもの。どの事業者にも属しません | 期間だけ | なし |
| 調査ノート | 開いているスレッドの `filter_ctx`（`source`）。新しいスレッドでは URL のものから作ります | `THREAD_SCOPE_APPLIED`（`tabs/ask/filterCtx.ts`）: 期間、曜日、時間帯、ダイヤ、系統。スレッドが保存する条件です | なし |
| 要因 ▸ 遅い区間 | 自分のもの（`tabs/segments/slowZoneScope.ts` の `slowZoneScope`）: URL の曜日と時間を読み替えた日種別と出発の時間帯、すべての系統、届いてからは直近の確定した週 | `SLOW_ZONE_APPLIED`: 曜日と時間帯 | なし |

系統別予測、遅延の記録（参考）、「比較」の計画した出発の地図、「比較」の乗換には、バーがありません。予測自身の系統の選択は、共有の `routes` 条件を読み書きし、それ以外の条件は届きません。遅延の記録（参考）は自分で系統と出発を選びます。乗換の一覧は、定義した組（`pair`）、その日種別の 1 つ（`pair_day`）、直近の確定した 28 日を読みます。どれも共有の条件ではなく、期間と日種別は数値の上に述べます。

`source` は、URL のスコープを別のスコープとその書き手に置き換えます。`actions={false}` は、保存したビューとピン留めを省きます。これらは URL のスコープを保存して並べるものだからです。`figures={false}` は、操作がスコープのまとめと期間のカバレッジを取得するのを止めます。どちらも、スコープの期間における 1 つの事業者の数値で、一覧（すべての事業者）、停留所と路線軸（事業者の外）、ライブ（期間なし）、遅い区間（自分の週）はその数え方をしないので、それらの操作は数値なしで表示されます。
`screen` は、URL のスコープより狭い範囲に答える画面にバーを合わせます。その `scope` はバーが示す値を上書きし、`labels` は値の言い方を置き換え、`controls` はある条件の操作を画面自身のものに差し替えます。`locked` は、スコープが何を持っていても画面が固定する条件を名指しします。それらはその値を淡く示し、何も開かず、リセットの対象にならず、行の下の 1 行の理由がわけを述べます。要因の画面は、この方法で時間帯を全日に固定します。比較の平日と土日祝は、2つの日種別を自分で並べるため、曜日をすべてに固定します。遅い区間は期間と系統を固定し、自身の操作は、平日か土日祝か、全日のない出発の時間帯、ダイヤだけを選べます。

- **言葉。** `components/scope/scopePhrases.ts` の `scopeTokens` が、スコープを条件ごとにラベル付きのトークン 1 つへ変え、それぞれが写す `scope_applied` のフィールドを名指しします。ダイヤ、停留所、方向、早発の許容幅は、設定されたときだけトークンになります。名前で選んだ路線は、系統の数ではなく、その路線と変種の数として読めます。`scopeTitle` と、保存したビューの提案名は、同じ言葉を再利用します。バーは、ラベルがすでに条件を名指ししているので、いくつかの値を短くします。既定値は「すべて」か「全日」、ダイヤは日種別だけ、方向はその文字、早発の許容幅は「1分まで」か「すべて定時扱い」と読みます。期間は日数をヒントとして添え、事業者のフィードがそのうち少ない日数分しかデータを持たないときは、観測日数も添えます（「30日・観測28日」）。
- **カバレッジ。** `useScopeCoverage` は、期間だけについて `GET /api/{agency_id}/scope/coverage`（`pipeline/reports/feed_coverage.py`）を読みます。事業者、from、to でキーを付けるので、ほかの条件を変えても再取得せず、前の期間の答えも保たないので、件数が違う日付のそばに残ることはありません。期間の暦日は 3 つに分かれます。観測済み（事業者の `agg_daily_trend` がその日を持つ）、欠測、保留（`last_closed_jst_day()` より後で、履歴にまだない）です。曜日とダイヤの条件は件数を変えないので、平日の絞り込みが欠測と読まれることはありません。事業者より少ない日にしか走らない系統は、フィードがそれを見られる状態にあったかで判定します。過去の基準が使う規則（`feed_days`）です。
- **ポップオーバー。** どの条件もボタンで、自分の操作を `role="dialog"` のポップオーバー（`ScopePopover.tsx`）で開きます。フォーカスは中へ移ります。Escape で閉じ、フォーカスをボタンへ戻します。共有の Escape のスタック（`useTopmostEscape`）を通すので、その上に開いたオーバーレイがあれば、そちらが Escape を受けます。外側のクリックや、Tab が最後の操作を出ることでも閉じます。位置はバーの節に対して決まり、左へずらして収めるので、スマートフォンの画面からはみ出しません。操作は `scopeControls.tsx` にあります。
  - 期間: 事業者の最新のデータ日で終わるプリセット（下の操作のデータを参照）と、開始日・終了日（終わりより後の開始は無視します）。
  - 曜日: すべて、平日、土日祝、最後の 1 日を外せない 7 つの曜日トグル、ダイヤの選択。
  - 時間: 7 つの時間帯と全日。
  - 系統: グループ分けした系統の選択。
  - 定時の許容幅: 1/3/5 分（既定は 5 分）と、ドラッグが終わると書き込むスライダー。
- **操作のデータ。** ポップオーバーが開く、またはバーがピン留めされると、`useScopeSummary` が `GET /api/{agency_id}/scope/summary`（`api/routers/scope_summary.py`。`pipeline/reports/scope_summary.py` が計算します。数値は `agg_route_daily_dist` だけから、`feed_missing` は `agg_daily_trend` から）を読みます。
  - 期間の操作は、直近 90 日のデータを、遅延の配色（`delayRampVar`、`--d0`…`--d4`）で色づけした棒と凡例として描きます。各棒は日付と平均を名指しします。事業者のフィードがデータを持たない日（`feed_missing`）は短い印で描き、凡例はその印が描かれたときだけそれを名指しします。フィードにデータはあるものの、選んだ系統やダイヤが走らなかった日は、何も描きません。期間の日の一部が未観測のときは、ブラシの下の 1 文が、観測した日数と範囲、欠測の日を連続した区間として（最大 3 つ、それ以上は「ほかN日」と日数で）、まだ集計していない日（「集計前」）を述べます。期間にデータがまったくないときは、その旨を述べます。期間は輪郭で囲み、期間の外の日は薄くします。棒の上のブラシ（`PeriodBrush.tsx`）は、棒をまたいでドラッグして範囲を選ぶか、ハンドルをドラッグして一端を動かします。キーボードでは、各ハンドルを 1 日ずつ動かします（Home/End、1 週間は Page キー）。書き込みは、ドラッグ、キー、フォーカスが終わったときで、動かした端だけを書くので、窓の外の端は日付を保ちます。タップ、取り消したドラッグ、主ボタン以外は何も書きません。プリセットは、直近の 7、14、30 日と「収集開始から」（最古のデータ日から、最大 365 日前まで）です。
  - 曜日トグルは、その曜日の期間の平均遅延を示します。
  - 系統の選択の各行は、その期間の平均遅延を示します。
  - 許容幅の操作は、遅れの許容幅ごと（0〜10 分）の定時の割合を描き、現在の許容幅に印と読み出しを付け、各プリセットにその割合を名指しします。各段は、画面が数えるとおりに数えます（`pipeline/histogram.py: count_on_time`）。1 分と 5 分の段は、早発の境界があるとき、それがバケットの端にあれば正確で、集計の正確な列から読みます。それ以外の段はヒストグラムによる推定です。ヒストグラムの下限より下の 300 秒を超える `early` は、曲線を省きます。その下の早発の選択は `early` を設定します。1 分を超える早発なし（既定でパラメータなし。5 分のピルと合わせると `standard_m1_p5` の窓）か、早発をすべて定時扱い（`early=any`。1 分のピルと合わせると `legacy_60s` の窓）です。リンクがそれ以外の値を `early` に設定したときは、どちらも押された状態にならず、その下に名指しします。`early` が設定されている間に表示されるバーの早発の条件は、同じ選択を開きます。スコープのまとめも、スコープの `early` を同じように読むので、スコープが別の値を名指ししない限り、曲線の早発の境界は 1 分です。

  棒は期間と曜日の絞り込みを無視し、曜日ごとの平均は曜日の絞り込みを、系統ごとの平均は系統の絞り込みを無視します。それぞれ、その条件を選ぶためにあるからです。集計には時間、停留所、方向がないので、そのどれかを設定すると、操作は、数値が 1 日全体（とすべての停留所と方向）にわたるものだと述べます。リクエストは、まとめが答えるフィールドだけを送り（`scopeSummaryQuery`）、その数値を描く操作だけが取得します。
- **即時の適用。** 単一選択の変更は、すぐに書き込み、URL には `replace` で書きます。曜日と系統の操作は、選択を自分の「適用」の後ろに保留するので、作りかけの選択が画面に届くことはありません。
- **使われない条件。** 各画面は、メインのレスポンスの `scope_applied` を渡します。そのフィールドのどれも画面が使わなかった条件（`conditionUsed`）は、適用されません。バーは、それが既定値のあいだは省き、既定値と異なると、灰色で「この画面では使われません」と印をつけて示します（`barConditions`）。その操作は、開いて編集できますが、数値を描かず、取得もしません。既定値へ戻すとバーから外れるので、操作は閉じ、フォーカスはバーへ戻ります。曜日の操作はダイヤも持ち、時間の操作は時間帯か時間を設定するので、どちらのフィールドでも使用中になります。何も渡さない画面は、すべての条件を使います。画面が再読み込みされる間、バーは最後の答えを保つので、変更のたびに条件がすべて増えて縮み直すことはありません。画面が日を時間帯に分けるものの時間は取らないときは、バーと操作が時間帯を読み、時間の操作は、リンクが持ってきた時間を使われないものと述べます（「7時〜9時台はこの画面では使われません」、`scope.bar.unused_part`）。「リセット」がそれを消すまで続きます。スマートフォンでは、バーが操作を開く 1 行にまとまります。その行は灰色の条件を省き、画面が使わない条件の数で終わります。そうした時間も含みます（「使われない条件 2件」）。AnalysisTab は、そのレポートのレスポンスが画面に出ているときに初めて、レポートの map を渡します。スナップショットの文言は、使われない条件を違う形で印します（`docs/features/snapshots.md` を参照）。
- **プリセットとリセット。** 誰でも、名前を付けたビューを保存して読み込めます。このブラウザに保存し、バーの行の末尾（`PresetMenu`）にあります。系統のページ（`pageRoute`）では、系統を指定しないビューはその系統として表示され、メニューの最後に「マイ系統にピン留め」があり、その系統をレールの「マイ系統」にピン留めします。「リセット」（「条件をリセット」と名付けたもの）は、バーが示す条件（期間と灰色の条件を含む）が、リセットで戻る値と異なると現れ、バーが示すすべての条件（灰色のものも含む）をリセットします。系統のページは、自分の系統を保ちます。

## リクエストの経路

| フロントエンドのフック（`frontend/src/api/hooks.ts`） | エンドポイント | データソース |
|---|---|---|
| `useScopeSummary(agencyId, scope, enabled)` | `GET /api/{agency_id}/scope/summary`（`api/routers/scope_summary.py: scope_summary`） | `pipeline/reports/scope_summary.py: compute_scope_summary()` — `agg_route_daily_dist` の 4 回の読み取り（範囲、日ごと、曜日ごと、系統ごと）に、許容幅の曲線のためにマージしたヒストグラム 1 つを加え、`feed_missing` は `agg_daily_trend` から。ClickHouse は使いません。 |
| `useScopeCoverage(agencyId, from, to, enabled)` | `GET /api/{agency_id}/scope/coverage`（`api/routers/scope_summary.py: scope_coverage`） | `pipeline/reports/feed_coverage.py: compute_scope_coverage()` — 期間内の `agg_daily_trend` の日付の一意な集合を、期間の暦日と `last_closed_jst_day()` に照らして分けます。ClickHouse は使いません。 |
| `useReports(agencyId)` | `GET /api/{agency_id}/reports`（`api/routers/reports.py: list_reports`） | 静的なメタデータだけ — 固定の `_REPORT_TYPES` のタプルで、DB は読みません。 |
| `useReport(agencyId, reportType, ctx, options)` | `GET /api/{agency_id}/reports/{report_type}`（`api/routers/reports.py: get_report`） | リクエストごとにライブで計算します。`pipeline/reports/rankings.py` の `compute_ranking` / `compute_on_time` / `compute_worst_5min` / `compute_trend_series` / `compute_compare_ranking` / `compute_hourly_heatmap` が担当し、どれもリポジトリ共通の型に従います。事前計算した `agg_*` の高速経路を使い、`time_band` で絞ったリクエストでは ClickHouse へのライブのフォールバックを使います（`compute_hourly_heatmap` は `routes` の絞り込みでもそうします。`agg_hour_daily` がすべての系統をまとめて保つからです）。`AGENTS.md` と `ask-tab.md` の「ランキング系」の項目を参照してください。これらは Ask タブの `top_n`/`on_time`/`trend`/`cmp_service` ツールが呼ぶのと同じ関数です。`route_table` は `pipeline/reports/route_table.py` の `compute_route_table` を同じように読みます。既定では `agg_route_daily_dist` の正確なスカラー列を使い、それが答えられる定時の窓（`pipeline/histogram.py: exact_window`: 遅れの許容幅が 60 秒か 300 秒で、早発の許容幅がないか、300 秒までの 1 分単位のもの。`standard_m1_p5` の窓も含みます）でも同じ正確な列を、それ以外の窓ではマージしたヒストグラムを、`time_band` のもとや、ヒストグラムの開いた端のバケットにかかる許容幅（早発が 300 秒超、遅れが 1800 秒以上）ではライブの ClickHouse のスキャンを使い、その場合、定義は `live` と名指しします。`sort`/`order` を受け取り（`on_time` の `order` 以外のレポートでは 400）、`include_sparse` も受け取り、`rows_total` と `reliable_min_samples` を返します。`route_table` と `on_time` は `reference` も返し、一覧にある各系統自身の過去 90 日です（`compute_route_references`。「路線の表」▸「過去の基準」を参照）。`dwell_run` は代わりに `pipeline/reports/dwell_run.py` の `compute_dwell_run_decomposition` で `agg_route_daily_dwell_run` を読みます。ライブのフォールバックはなく、時間帯の絞り込みには代わりに明示的な `time_band_supported: false` を返します。`council_summary`（`pipeline/reports/council.py: compute_council_summary`）は、スコープの絞り込みのもとでの定時率を 1 行にまとめ、その日付についての事業者全体の運行率を並べ、`pipeline/reports/definition.py` の `DefinitionMeta` を `format_definition_footnotes` で脚注にし、`covered_days`/`window_days`（時刻表が計画する日数）、`delivered_missing`（率が欠けている理由）、`comparability`（同じ日付で事業者の一覧が事業者に順位を付けるか。`docs/features/reports-tab.md` と `docs/features/network-tab.md` の「比較可能性の判定」を参照）も添えて返します。`delay_certificate`（同じモジュールの `compute_delay_certificate`）は、しきい値を超えた個々の出発を、常にライブで ClickHouse をスキャンして求めます。その粒度の `agg_*` の高速経路はありません。各行は、便についてフィードが記録した最も早い停留所の名前と、読み込んだ時刻表がその停留所からその便を始めるかで終わり、時刻表がその停留所を名指ししないときは両方とも null です。CSV には「記録した停留所」と「始発の停留所」（はい/いいえ）として書きます。系統ごとのレポートはどれも、観測の生の `service_type`（フィード自身の `service_id`）では分けず、系統ごとにすべての観測で 1 行です。`ranking`/`ranking_best`/`on_time`/`worst_5min`/`route_delay` のタプルの行では、2 番目の要素が有効なサービスの絞り込みを名指しし、ないときは null です。`route_delay` はすべての系統に対する `compute_ranking` です。ダイヤで分けると系統ごとの観測が薄くなるので、下限は `RANKING_MIN_SAMPLES` ではなく `MIN_GROUP_SAMPLES` です。ほかの一覧と同じく `dow` と `service` の絞り込みに従います（`service=土日祝` は事業者の土日と祝日の日付を `api.range.resolve_service_dates` から取るので、平日にあたる祝日は土日祝の日です）。`compare_ranking` も同じように日を分けるので、2 つの側はそれぞれそのダイヤの `route_delay` と一致し、`hourly_heatmap` と同じく service の要素を持ちません。`ranking`/`ranking_best` は、`include_sparse=1` がない限り、観測が `RANKING_MIN_SAMPLES` 回未満の系統を除き、`rows_total` と `reliable_min_samples` を返すので、画面は何行が条件を満たしたかを述べ、薄い行に印を付けられます。系統の一覧（`route_table`、`ranking`、`ranking_best`、`on_time`、`worst_5min`、`compare_ranking`、`route_delay`）は、`include_retired=1`（画面の `retired=1`）がない限り廃止された系統コード（`pipeline/route_catalog.py: retired_route_codes`）を除き、`include_zero_delay=1`（画面の `zero_delay=1`）がない限り、すべての観測がちょうど遅延 0 秒と読める系統、つまり遅延を報告せず時刻表を返しているフィード（`zero_delay_route_codes`。窓内の事業者の最終日までの少なくとも `ZERO_DELAY_DAYS` 日と、少なくとも `ZERO_DELAY_MIN_SAMPLES` 件の観測で判定）を除きます。両方に当たるコードは廃止として数えます。どの組み合わせでも、残りの系統の一覧は同じで、`retired_rows`/`zero_delay_rows` は、それぞれがそのうちいくつを占めるかを述べます（`pipeline/route_catalog.py: route_list`）。`route_table` は、順位を付けるすべての系統について数えます（`left_out_counts`）。残したものは `limit` の上に加わります。`on_time` はすべての系統を評価し、同じ数え方の `rows_total` を返すので、呼び出し側はすべての系統に届きます。`order=best` でない限り定時率の最も低いものから並べ（このレポートと `route_table` 以外では 400）、各行の 7 番目の要素 `margin_pp` は、率の 95% の Wilson 半幅を、ポイントで 0.1 に切り上げたものです。「誤差大」のバッジと、CSV の `誤差(±ポイント)` 列がそれを示します。`compare_ranking` も `rows_total` を返すので、API の最長の一覧がなお、比べたすべての系統に届かないとき、比較の棒がそう述べられます。また、`limit` が何件を示すかにかかわらず、一覧が残すすべての系統についての答えである `compare_summary`（`summarize_compare`）も返します。CSV のとき、または一覧が系統を残さないときは null です。`delay_certificate` も `rows_total` を返し、同じスキャンで数えます。`limit` が最も早い便だけを一覧に残したときは、要約の文章と CSV の脚注がそう述べます。`?format=csv` は、同じ行を UTF-8 BOM 付きの CSV として `_csv_response` でストリームします。 |
| `useDelayRecordTrips(agencyId, date, route)` / `useDelayRecordStops(agencyId, date, route, trip)`（どちらも `DelayCertificateLookup` を動かします） | `GET /api/{agency_id}/delay_record/trips` / `GET /api/{agency_id}/delay_record/stops`（`api/routers/reports.py: get_delay_record_trips` / `get_delay_record_stops`） | `pipeline/reports/delay_record.py` の `compute_record_trips` / `compute_record_stops`: 1 日、系統（と便）を、共有の重複排除のもとでライブの ClickHouse でスキャンし、読み込んだ時刻表がその日にその便を走らせるときだけ、その時刻表から名前を付けます。`docs/features/reports-tab.md` を参照してください。 |
| `useForecastOverview(agencyId)` / `useForecastHeatmap(agencyId, route)`（どちらも `RouteForecastSection` を動かします） | `GET /api/{agency_id}/forecast/overview` / `GET /api/{agency_id}/forecast/heatmap?route=...`（`api/routers/reports.py`） | どちらも `agg_route_hour_dow` を読み取りのたびにまとめ直します（季節ナイーブの基準で、予測では**ありません**。どちらのレスポンスも `disclaimer` の文字列を持ちます）。`ml_forecast` フラグがオンのとき（既定ではオフ）、新しい `agg_route_forecast_ml` の行が、対応するセルを置き換えて `source: "ml"` と印され、免責の文は、一部のセルが予測モデルの推定だと述べます。ML の値は平均ではなくモデルの点予測なので、`forecast/overview` の `worst` もその帯の `source` を持ち、節は、ML 由来の最悪の窓を期待される遅延として述べ、系統の数値を、詳細では平均ではなく「期待」と名指しします。ヒートマップの ML のセルは `q10`/`q90`（過去の平均のセルでは null）も持ちます。10〜90 パーセンタイルの範囲で、節はそれを、そのセルと、系統の見出しの直近の時間について「10回中8回は…の範囲」と述べます。帯には決して付けません。時間や系統をまたいで平均した境界は、80% の範囲ではないからです。点が範囲の外にある範囲は示しません。帯は、すべての時間（事業者のグリッドでは、すべての系統と時間）を、過去の観測で重み付けしてまとめ、予測があればその数値、なければ過去の平均を使います（サーバー側は `summarize_agency_overview`、系統は `collapseToBands`）。`_fetch_ml_cells` は、その重みのために、各予測行自身の系統と時間の履歴を結びます。系統の見出しは、直近の時間を先に、次に直近の帯とその時間を名指しします。どこかのセルがモデルのものであるとき、代わりに過去の平均を示すセルや帯は、輪郭で囲まれ、そのラベルと凡例で名指しされます。`forecast/overview` の系統の一覧は、各系統のスパークラインのために、`agg_route_daily` の直近 7 日の分析済みの日も結びます（ベストエフォート。そこでの失敗は 500 ではなく、スパークラインなしに落ちます）。どちらのレスポンスも日付を名指しします。`forecast_days` は ML の各曜日の行が予測するサービス日を挙げ、`history_from`/`history_to` は、過去の平均がまとめる分析済みの日を区切ります。`agg_route_hour_dow` は日付を持たないので、一覧は同じ行（予定の時刻があるもの）を持つ `agg_hour_daily` から、ヒートマップは、その系統の `agg_route_daily` の日（外側の境界）から読みます。一覧の `recent_from`/`recent_to` は、`agg_route_daily` のスパークラインの窓で、スパークラインのクエリ自身が読むので、スパークラインがないときは常に null です。スパークラインと同じく、範囲の読み取りが失敗すると、500 ではなく null の日付に落ち、まとめた行のない系統では、ヒートマップは系統の範囲を読みません。節は、グリッドの上にそれらの日付を述べ、各予測行に日付を付け、系統の一覧を、過去の観測という自分の見出しの下に分けて置きます。グリッド、棒、系統の棒は、共有の遅延の段（`delayRampVar`、`DelayScaleLegend` がラベルを付けます）で色づけされ、それは分に固定されているので、ビューがほかに何を持っていても遅延の色は変わらず、時間ページのほかのグリッドと一致します。 |

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/AnalysisTab.tsx` | 分析タブの外枠: レポートの種類の選択、`TrendBlock` の組み立て |
| `frontend/src/components/analysis/WhyAnalyses.tsx` | 要因の分析: `DwellRunBlock`、雨と長い間隔のパネル、表示できない分析の一覧 |
| `frontend/src/tabs/RouteTableScreen.tsx` | 「路線」の画面の並べ替えできる表 1 つ（`route_table`） |
| `frontend/src/components/analysis/RouteReference.tsx`, `routeReferenceText.ts` | 各系統の過去の基準: 表の凡例とチップ、系統のページの注記 |
| `frontend/src/components/ReportTable.tsx` | 汎用のレポート行の表の描画 |
| `frontend/src/components/analysis/RouteDelayGroups.tsx`, `routeDelayGrouping.ts` | `route_delay` レポートの本体: 系統別遅延の一覧を遅延の 4 段に畳み、最も遅い段を開き、1 つの一覧として順位を付けます |
| `frontend/src/components/charts/DailyChart.tsx` | トレンドレポートの日ごとの折れ線グラフ |
| `frontend/src/components/charts/HourlyHeatmap.tsx` | トレンドレポートの時間ごとのヒートマップ |
| `frontend/src/components/charts/DowBandGrid.tsx` | `BandGrid`/`Legend` — `RouteForecastSection` が使う、曜日×時間帯のグリッド |
| `frontend/src/components/charts/HeatSurface.tsx`, `heatSurfaceModel.ts` | トレンドレポートの曜日×時間の面: 2 つの断面、薄い低信頼のセル、生成する行・列の薄め規則 |
| `frontend/src/components/analysis/TrendAnswerHeading.tsx`, `frontend/src/components/charts/trendAnswer.ts` | トレンドレポートの答えの見出し（最も遅れやすい曜日と時間帯、その平均と根拠）と、面の下の根拠の注記 |
| `frontend/src/components/analysis/CompareAnswer.tsx` | `compare_ranking` の答えの見出し（比べたすべての系統で遅いほうの日の種類、両方の平均とその根拠）と、一覧の上の系統の内訳 |
| `frontend/src/components/charts/CompareBars.tsx`, `compareBarMath.ts` | `compare_ranking` レポートの本体: 差で順位づけた 1 本の軸のダンベル、上位 10 件と畳んだ残り、行ごとの差の数値 |
| `frontend/src/components/charts/delayAxis.ts` | 段のある遅延の軸（6/12/18/24 分）。比較の棒と、事業者の一覧の画面の事業者の棒が、それぞれ自分の数値から選びます |
| `frontend/src/components/RouteForecastSection.tsx` | `route_forecast` レポートの本体（事業者全体と系統ごとのビュー） |
| `frontend/src/components/InsightHint.tsx` | レポートの種類それぞれを説明する `?` のヒントのポップオーバー |
| `frontend/src/routes/destinations.ts` | 画面ごとのレポートの種類の一覧、`reportHref`（レポートへのリンクがすべて通る、レポートの種類から画面への対応）、路線の表の並べ替えと `routeTableView` |
| `frontend/src/routes/legacyRedirects.tsx` | `analysis/<segment>`、`reports/:reportType`、`forecast` を、そのレポートを載せる画面へ送るリダイレクト |
| `frontend/src/api/hooks.ts` | `useReports`、`useReport`、`useForecastOverview`、`useForecastHeatmap`、`useDelayRecordTrips`、`useDelayRecordStops` |

**バックエンド**

| ファイル | 役割 |
|---|---|
| `api/routers/reports.py` | `/reports`（一覧）、`/reports/{report_type}`（計算と CSV）、`/forecast/heatmap`、`/forecast/overview`、`/delay_record/trips`、`/delay_record/stops` |
| `pipeline/reports/rankings.py` | レポートタブの 7 つの `compute_*` 関数 |
| `pipeline/reports/route_table.py` | `compute_route_table`/`sort_route_table` — 「路線」の表。数値は、数値ごとのレポートが計算するものと同じです。`compute_route_references`/`route_references_for` — 各系統の過去の基準 |
| `pipeline/reports/reference.py` | 過去の基準の窓と見送りの規則。概況の見出しと各系統の基準が共有します |
| `pipeline/reports/dwell_run.py` | `compute_dwell_run_decomposition` — `dwell_run` レポートの読み取り側 |
| `pipeline/reports/council.py` | `compute_council_summary`/`compute_delay_certificate` — `council_summary`/`delay_certificate` レポートの読み取り側 |
| `pipeline/reports/delay_record.py` | `compute_record_trips`/`compute_record_stops` — 利用者向けの遅延記録の便と停留所ごとの読み取り |
| `pipeline/data_sources.py` | `source_of`/`credit_line` — 事業者のフィードのオープンデータの出典と、そのプレーンテキストのクレジット（CSV の前書きの最後の行）。`frontend/src/components/dataSources.json` と `credits.*` のロケールキーから読みます |
| `pipeline/reports/definition.py` | `DefinitionMeta`/`resolve_definition_meta`/`format_definition_csv_line`/`format_definition_footnotes` — どのレポートや比較のビューも示す、共有の定時・遅れの定義のメタデータ |
| `pipeline/dwell_run.py` | 純粋な滞留と走行時間の計算（予定 + `arr_delay`/`dep_delay` → 実際のタイムスタンプ → 滞留と走行の秒数）。analyze 時のビルダーと読み取り側が共有します |
| `pipeline/histogram.py` | 固定幅のヒストグラムのバケット化とパーセンタイルの計算。任意の `(lo, hi, width)` の境界を受け取るので、`pipeline/dwell_run.py` が自分のバケットの尺度で再利用できます |
| `pipeline/reports/forecast.py` | `summarize_agency_overview`、`summarize_expected_delay_heatmap`、`hourly_cells_to_dow_band` — 予測エンドポイントのペイロードを整えます |
| `pipeline/analyze.py` | 高速経路と予測エンドポイントが読む `agg_*` テーブルをすべて作ります。ただし `agg_route_forecast_ml`（`pipeline/ml_forecast_ingest.py` が読み込む）は除きます。`agg_route_daily_dwell_run` を含みます（静的な時刻表を読み込んだ `static_join` の事業者のみ） |

## 手動での確認方法

**自動テスト:**

- バックエンド: `tests/api/test_reports.py`、`tests/api/test_forecast_heatmap.py`、`tests/api/test_forecast_overview_endpoint.py`、`tests/unit/test_forecast_heatmap.py`、`tests/unit/test_forecast_overview.py`、`tests/unit/test_reports_rounding.py`、`tests/unit/test_dwell_run.py`（純粋な滞留と走行時間の計算）、`tests/pipeline/test_analyze.py` の `agg_route_daily_dwell_run` のケース、`tests/unit/test_definition_meta.py`（定義メタデータの解決と描画。CSV の行と、ロケールに応じたレポートのテンプレートの脚注の両方）、`tests/unit/test_council_report.py`（純粋な予定 → 実際の時刻の計算）。
- フロントエンド: `frontend/src/components/ReportTable.test.tsx`、`frontend/src/components/charts/DowBandGrid.test.tsx`、`frontend/src/components/charts/HeatSurface.test.tsx`、`frontend/src/components/charts/heatSurfaceModel.test.ts`、`frontend/src/components/analysis/CompareAnswer.test.tsx`、`frontend/src/components/charts/CompareBars.test.tsx`、`frontend/src/components/charts/compareBarMath.test.ts`、`frontend/src/components/RouteForecastSection.test.tsx`、`frontend/src/tabs/destinationTabs.test.tsx`、`frontend/src/tabs/RoutesIndex.test.tsx`（どの画面がどのレポートの種類を載せるか、`sort`）、`frontend/src/routes/destinations.test.ts`（どのレポートの種類にも、ちょうど 1 つの置き場があること）。

**手動のクリック確認**（`make serve` と `make frontend-dev`）:

1. `make bootstrap && make serve`（と `make frontend-dev`）。先にデータを読み込みます。`make fetch-ingest`（または `make load_static` のあとに `poetry run python gtfs_pipeline.py ingest_live`）、続いてその事業者に `make analyze` を実行します。そうしないと、どのレポートもデータなしの空の状態になります。
2. レールの「時間」をクリックします。URL は `/agencies/:agencyId/time` になり、最初のレポート（`trend`）が選ばれているはずです。
3. 時間のレポート行で、レポートの種類のボタンを順にクリックします。URL の `report` パラメータが更新され、本体は、表（CSV のダウンロードリンクが動くもの）か、`trend` なら、最も遅れやすい曜日と時間帯を示す見出し（ないときはレポート名）の下に、曜日×時間の面、期間と定義の注記、日ごとのグラフ、時間ごとのヒートマップを示すはずです。要因と「比較」（`by=periods`）を開きます。一覧のない全幅のレポート 1 つが出て、`?report=` が何を持っていても同じレポートのはずです。`/agencies/:agencyId/routes?report=on_time` を開きます。路線の表が定時率の低い順に並び、別の並べ替えを選ぶと、URL の `report` が `sort` に置き換わるはずです。
4. 時間で「系統別予測」をクリックします。事業者全体のグリッドと系統の一覧が出るはずです。節の系統の選択で系統を 1 つ選ぶと、ビューが系統ごとの詳細（帯にまとめたグリッド、最悪の窓の文）に切り替わるはずです。
5. スコープバーの期間、曜日、時間を変えます。選んだレポートが、新しい数値で再取得されるはずです。

## i18n

- フロントエンドの文字列は、`frontend/src/i18n/locales/{ja,en}.json` の `reports.*` 名前空間にあります（キーの対応は `npm run lint:i18n` で CI が検査します）。加えて `forecast.*`（`RouteForecastSection` と共有する曜日のラベル）と `time_bands.*`（各時間帯の名前と時間）があります。載せる画面のレールのラベルは `nav.routes`、`nav.time`、`nav.why`、`nav.compare` です。
- サーバー側の CSV の列見出しは、`api/routers/reports.py` の `_REPORT_CSV_COLUMNS` に日本語で直接書いてあります（運用者向けのダウンロードで、`_LOCALES` は通しません。レポートの列の組が変わったら、この表を直接更新します）。
- JSON のレポートレスポンスと CSV の書き出しはすべて、`definition` ブロック（`pipeline/reports/definition.py`）を持ち、数値を出した定時・遅れの許容幅、測定点、重複排除の規則、除外のしきい値を述べます。`get_report` が検証するのと同じ許容幅のパラメータから解決し、直書きはしないので、許容幅を変えた書き出しが、黙って既定のものと読めてしまうことはありません。その `preset` が窓を名指しし、何も名指ししないリクエストでは `standard_m1_p5` です。CSV では、列見出しの前の 1 セルの前書きの行で、UI では `DefinitionMetaBlock` が、API レスポンスの `definition` フィールドから描画します。
- ブロックは、算出方法の版（`method_version`。`DELAY_ANALYSIS.md` の「算出方法の版」を参照）、その `source`、`built_at` も名指しします。`built_at` は、analyze が事業者の集計のどれかを最後に書き直した時刻です（`agg_table_state`。何も作り直さない実行は残しません）。行がライブのスキャンから来るとき（`pipeline/reports/rankings.py: report_reads_aggregates`: 時間帯、系統の絞り込みのもとのトレンドのヒートマップ、遅延記録）、`source` は `live` で、`built_at` は null になり、刻印は「対象外（ライブ集計）」と言います。ビルドが記録されていない集計のビューは「不明」と言います。CSV の前書き、協議会向けレポートの脚注、遅延記録の要約は、いずれもこの刻印を持ちます。`stamp_build` は行より先にそれを読み、analyze がもっと新しいビルドを記録したときはコンピュートのキャッシュを忘れるので、キャッシュされた行が、後のビルドの日付の下に残ることはありません。
- `method_version` は、analyze がなお作り直しうる日付を対象にします。集計とは別に、`pre_floor_methods` が、リクエストの日付のうち各事業者の保存の下限より前のものを、それを固定した削除が記録した算出方法とともに（記録がなければ null で）挙げます。CSV の前書き、脚注、`DefinitionMetaBlock` は、その方法が現在のものでないとき、または記録されていないときだけ、それらのための行（「保存期間を過ぎた日の算出方法」）を加え、スコープが複数の事業者を挙げる刻印では、事業者ごとに名指しします。下限については、`docs/ops-monitoring-deploy.md` の「保存の下限と `updates` の削除」を参照してください。
- 刻印は、数値が何から作られ、どの時刻表が有効だったかも述べます。`value_basis` は `feed_prediction` で、すべての数値は、事業者のフィードが各停留所について最後に予測した遅延から計算したもので、観測した通過からではありません（「値の根拠」）。`prediction_validations` は、スコープの各事業者に、その予測について `prediction_validations` に記録された最新の検証（[prediction-validation.ja.md](prediction-validation.ja.md)）を与えます。対象にしたサービス日と定時の窓、そして予測から求めた定時率が、観測した通過から求めたものより何ポイント上か下かです（「予測値の検証」）。リクエストの日付にかかわらず最新のもので、ライブのスキャンもそれを読み、記録がなければ null です。CSV の前書きと脚注は、それを値の根拠の直後に、`DefinitionMetaBlock` はそれで始まる段落の後に出します。どれも差を 1 度だけ丸めて出し、null なら何も出しません。`timetable_versions` は、事業者ごとに、ある日に有効だった時刻表のそれぞれ、記録された時刻表がどれも覆わない日については、観測の大半が取り込まれた時刻表（`agg_schedule_revision_daily`）と、リクエストの日のうちいくつを覆うかを挙げ、続いて何も記録されていない日を挙げます（「時刻表」）。それらは、まだ分析していない日、またはバージョンを刻まない取り込みの日です。版は、読み込んだ zip の名前、`gtfs_static_YYYYMMDD` が持つ取得日、そして `content_hash`（時刻表のアーカイブが名前を対応づける内容の最初の 8 桁の 16 進。`static_version_map`）で名指しされるので、同じハッシュを持つ 2 つの名前は同じ時刻表を運び、別の内容で再取得された名前は別のハッシュを示します（「内容ハッシュ」）。ハッシュは、対応表の Postgres のミラー（`static_version_contents`。`pipeline/static_archive.py` が各対応の行の直後に書きます）から、名前ごとに主キーで 1 回引いて読み、ClickHouse からは決して読みません。アーカイブが対応づけない名前は何も持たず、ミラーへまだ移行していないデータベースのどの名前も同じです。集計については、名前がハッシュを持つのは、その事業者のアーカイブを結合した集計が、名前がその内容に対応づけられた後に最後に作り直されたときだけです（`agg_table_state.built_at` と、ミラーの `archived_at` を、ミリ秒まで比べます）。対応づけし直すと、それらのテーブルの状態が消えるので、analyze が作り直すまで、それらの古い数値の横の刻印はハッシュを持ちません。ライブのスキャンは、その行を振り分けた結合が各名前を対応づける内容（`pipeline/live_filing.py: schedule_join`。`api/routers/reports.py: _scanned_schedule` がリクエストごとに 1 度読みます）を持ち、ミラーのものは決して使いません。別のプロセスで行った対応づけし直しは、そのキャッシュした結合が失効すると、行と刻印の両方に届きます。バージョンを刻まない取り込みの事業者にはその結合がなく、ライブの刻印もハッシュを持ちません。ライブのスキャンも時刻表を名指しし、analyze と同じく、すべての観測を、そのサービス日に有効な時刻表のもとに振り分けるので（`pipeline/live_filing.py`）、数値は集計と一致します。analyze が振り分け直した日は、その日の振り分けが保たれている間、それが書いた振り分け済みの行から読みます（`pipeline/refiled.py`）。analyze が最後に走ってから、読み込みや範囲によって有効な版が動いたときは、ライブのスキャンはすでにその日を新しい版のもとに振り分け、analyze がそれを書き直すまでアーカイブを結合し、その刻印は、analyze が記録した版ではなく新しい版を名指しします。名前は、リクエストごとに索引付きの読み取り 1 回（`pipeline/reports/schedule_revision.py: read_schedule_days`）から来て、算出方法の刻印と同じ 4 か所に描画されます。トレンドのグラフの `timetable_version` の注記は、同じ保存済みの日ごとの版を、ライブの振り分けを通さず、自分のリクエストで読むので、読み込みや範囲が版を動かした後は、analyze が再実行されるまで、ライブのスキャンの刻印と異なりえます（[annotations.ja.md](annotations.ja.md)）。
- 刻印は次に、各日の観測がどこから来たかを述べます（「観測データ」）。`source_mix` は、事業者ごとに、リクエストの日のうち、観測の大半がコレクターのアーカイブから来た日（`archive_days`: その日にコレクターが行ったすべてのポーリング）、ライブの経路から来た日（`live_days`: アプリがリアルタイムで受け取ったものだけ）、どちらでもない日（`none_days`: 観測がない、まだ分析していない、または出どころを数える前に分析した日）がいくつあるかを挙げます。3 つの合計は範囲に一致し、同数ならライブと読みます。観測の数ではなく日数で数えるのは、ライブの日の観測はアーカイブの日よりはるかに少なく、観測の割合では、ほぼすべてがアーカイブと読めてしまうからです。analyze は、各日の行を出どころごとに `agg_feed_health.archive_rows`/`live_rows` へ数え入れ（`pipeline.clickhouse.LIVE_SOURCED` が両者を見分けます）、`stamp_build` は、ライブのスキャンでも、範囲に対する索引付きの読み取り 1 回でそれを読みます。同じ 4 か所に描画され、2 つの出どころが何かを述べる 1 つの節が付きます。それらの列へまだ移行していないデータベースでは、`source_mix` は null で、行はレポートを失敗させず、省かれます。
- 刻印は、絞り込みが横の数値をどれだけ狭めていても、期間の事業者全体のフィード品質で終わります（「フィード品質」）。`feed_quality` は、事業者ごとに、事業者の一覧の観測カバレッジ（`coverage_pct`、`coverage_planned_trips` のうち `observed_trips`）と、クランプの割合（`clamp_pct`）を、比較可能性の関門自身の規則で保ちます。そのため、レポートも、一覧も、フィード品質のスコアカードの月も、同じ日々について一致します。3 つとも、カバレッジを、挙げた事業者のどれかが観測した最新の日で終え、クランプの割合を期間全体で数えます。それぞれの横に、関門のフラグ（`coverage_low`、`clamp_high`）と、判定に使ったしきい値があります。
  - **欠けた数値。** 計算できない数値は、理由（`coverage_missing`: `no_data`、`unmatched`、`no_plan`、`no_plan_observed`、`unreadable`、`clamp_missing`: `no_data`）を添えた null で、0 にはなりません。`no_data` は、期間に集計の観測がまったくないという意味で、そのそばにあるライブのスキャンは、analyze がその日に届く前でも、一覧にできます。
  - **言い回し。** フラグの付いた数値は、一覧が順位を付けない理由を述べるのと同じ言葉で述べます。
  - **読み取り。** `stamp_build` は、事業者 1 つの数値を `pipeline/reports/network.py: compute_agency_feed_quality` で読みます。挙げた事業者ごとに、最新の観測日の確認、計画についての一覧の運行率の読み取り、`agg_feed_health` です。結果は、compute 関数と同じくキャッシュします。集計については、ビルドの確認の後に読むので、作り直しが先にそれを消します。ライブのスキャンも、そのキャッシュから数値を述べるので、作り直しに最大でその TTL だけ遅れることがあります。
  - **協議会向けレポート。** 判定が裁く数値を、一覧のキャッシュした行から述べ、自分では読まず（`stamp_build` の `read_feed_quality=False`）、自分の品質の注記を省きます。判定がないときにだけ、一覧と同じ方法で自分で読みます。
  - **古い定義。** 刻印が数値を持つ前に保存されたものは `feed_quality` を持たず、その行なしで描画されます。読み取りが失敗したときは数値を省き、計画の読み取りだけが失敗したときは、カバレッジが `unreadable` と読めます。
- クレジットの上に、レポートの CSV の前書きは、期間の注記を挙げます（`docs/features/annotations.md` の「レポートの CSV」）。
- どの CSV の書き出しも、前書きの最後、列見出しの直前に、数値の背後にあるオープンデータの 1 セルのクレジットを置きます。事業者の `feed_url` についての `pipeline/data_sources.py` の `credit_line` で、青森市営バスのファイルは、改変の注記つきの CC BY のクレジットを、広島の事業者のファイルは、広島のバス協会の CC0 の儀礼的なクレジットを持ち、両方が付くことはありません。リンクの名前にはそれぞれ URL が続きます。CSV のセルはリンクを持てないからです。上の日本語だけの行と違い、クレジットは UI の言語です。ふつうのダウンロードのリンクはブラウザの `Accept-Language` を送りますが、これは UI の言語と同じとは限らないので、`CsvLink` と `ExportMenu` の `fileLinks`（路線の表のファイル）は、すべてのレポートの CSV のリンクに `lang`（`contentLocale` から `ja`/`en`）を加えます。`get_report` は、クレジットを `lang` の言語で、なければ `Accept-Language` の言語で書きます。`lang` はほかの行を変えず、`format=csv` がないと 400 です。どの出典も覆わないフィードは、行を加えません。出典の一覧と文言は、フロントエンドの `dataSources.json` と `credits.*` のロケールキーから読み、コピーはしません（`docs/features/reports-tab.md` を参照）。
