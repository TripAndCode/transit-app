# 事業者比較（ネットワークタブ）

[English](network-tab.md) | 日本語

期間を指定して事業者全体の状態を見る一覧です。データが比較を支える事業者は平均遅延の順に並べ、それ以外の事業者は、順位を付けない理由を添えて、名前順にその後ろに載せます。順位は、並べるすべての事業者についての主張なので、この一覧はデータが裏付けられるものだけに順位を付けます。[比較可能性の判定](#比較可能性の判定)を参照してください。いま持つ値はすべてフィードの予測遅延です。一覧はそれに順位を付けないので、観測した通過から作る値ができるまでは、すべての事業者を順位なしで載せます。

## 画面への入り方

- ルート：事業者どうしの比較、`/agencies/:agencyId/compare?by=agencies`。`frontend/src/tabs/CompareTab.tsx` が描画します（レールの「比較」項目、`nav.compare`）。二つのボタンの切り替え（`compare.mode_periods` / `compare.mode_agencies`）が `by` を決めます。`by=agencies` でこの一覧を、それ以外の `by`（初期値は `periods`）では `compare_ranking` の報告を表示します。ページの見出しの下の1行が、選んだ比べ方が答える問いを示します（`compare.question_<mode>`）。`/agencies/:agencyId/network` と `analysis/compare?mode=agencies` は、残りのクエリ文字列を保ったままここへ転送します（`mode=agencies` は `by=agencies` になります）。ブックマークされた `/network` だけの URL も、`frontend/src/routes/legacyRedirects.tsx: RedirectNetworkToAgencyNetwork` が転送します（最後に使った事業者へ、記憶がなければ `/` へ）。
- 最上位のコンポーネント：`frontend/src/tabs/NetworkTab.tsx`。この一覧のエンドポイントは、範囲の `from`/`to` の日付だけを読みます（エンドポイント自身の docstring のとおり、事業者全体の比較）。`scope_applied` がそのことを示し、共通の曜日・サービス・時間帯・系統、停留所、方向、許容の絞り込みは値を変えません。その他の範囲のパラメータは URL に残ります。

画面に見えるものと操作：

- **見出し上の小見出し、タイトル、説明文**と、各列（平均遅延、定時率とその区間、観測カバー率、順位付けの規則と判定のしきい値、観測数、フィードの状態、鮮度、データ範囲）を説明する、折りたたみの「この表の見方」の `<details>`。
- **条件バー**：共通の `ScopeBar`（`frontend/src/components/scope/ScopeBar.tsx`）で、エンドポイントの `scope_applied` を通して読みます。それが返るまでは `BOARD_SCOPE_APPLIED`（期間だけ）を使います。つまりこの行は期間だけを使い、どの画面も使う期間の操作（プリセットと開始・終了日。日ごとのグラフは、値が一つの事業者のものなので出しません）で、`from`/`to` を書きます。URL が初期値から変えているその他の条件は、行の中で灰色に表示します。その条件は、それを使う画面のために値を保ち、リセットで初期値に戻るまで残ります。保存した表示やピンは持ちません。
- **事業者カードの一覧**：期間に観測のある事業者（`data_to` が null でない事業者）ごとに一枚のカードです。比較できる事業者（`comparable`）が先で、クライアントで平均遅延の大きい順に並べます（`byDelayDescending`）。データが途絶えた事業者は現在の事業者の後です（`dataRank`）。その下に、控えめな `h3` の区切り（「順位を付けない事業者」）と、名前順に並べることを伝える一行があります。その後ろにほかの事業者を名前順に並べます（`byAgencyName`、事業者選択の日本語の照合順。API は `agency_id` 順で返し、遅延では並べません）。それぞれに `comparable_reason` を、満たさなかった値としきい値とともに言葉で添えます（例：「観測カバー率 41.0%（70%未満）」）。区切りは、すべての事業者に順位が付くときは出さず、一つも付かないときは一覧の先頭に出ます。期間に観測のない事業者にはカードを作りません。一覧の後の一行（`NoDataLine`）がそれらを名前順に並べ、それぞれがその事業者のライブの画面へのリンクで、現在の事業者には「表示中」が付きます。ダッシュだけのカードは、値のある事業者を画面の下へ押しやるだけで、名前以上のことを伝えないからです。その下の根拠の一行が、値のある事業者の数、もとにした観測（その `samples` の合計）と期間を示し、続けて順位を付ける条件（観測した通過時刻から作る値であることと、判定のしきい値）を一度だけ示します。「途絶えた」は事業者選択の規則です（`components/agencyDirectory.ts` の `hasStopped`）。その行の `data_to` が、一覧の最新の `data_to` より3日以上古いと途絶えたとし、その行は事業者選択の「<日付>を最後に更新なし」と読みます。各カードが示すもの：
  - 事業者名（その事業者のライブの画面へのリンク。URL が明示している範囲のパラメータだけを引き継ぐので、初期値の期間はそこでも移動し続けます。`routes` と `stop` は一つの事業者のコードを指すので引き継ぎません）。
  - 期間と違うときだけ、その事業者自身のデータの範囲（期間自体は小見出しに同じ日付の形式で示します）。
  - 平均遅延と、定時率とその95%区間をその下に（区間は、便数で範囲を示せないときと、区間の対象ではない利用者数で重み付けした表示では出しません）。
  - 観測カバー率（「観測カバー率 90.0%（計画1,000便中900便）」。測れないときは「—」）。
  - 期間の計画便数（`planned_trips`。読み込み中の時刻表の `planned_trip_count` は使いません）。時刻表が期間の一部の日だけを計画するとき（日ごとに保存した数または読み込み中の時刻表によって）、「時刻表に計画があるN/M日分」と添え、一覧の下の注が、計画にもとづく値はそれらの日だけを数えていると述べます。
  - 運行率（実行した便 ÷ 計画便数）。誤解を招く100%を出さずに「—」と読み、その後ろに `delivered_missing` の理由を添えます。理由は、期間に計画がない、運休を伝えられない配信形式、ライブの確認結果が出ていない配信、期間またはその終わりまでの90日間に、実行されなかった便を一つも報告していない配信（`feed_reports_no_cancellations`）のいずれかです。運行されなかった便は、CANCELED の便、または報告するすべての停留所が遅延ありか SKIPPED の便で、どちらも報告しない停留所はどちらにも数えません。この場合は計画から外れるものが決してないので、何が走っても割合は100%と読んでしまいます。根拠は `agg_service_delivered_daily` の行なので、この確認は Postgres を読み、`updates` は読みません。配信が一つでも報告すれば割合が戻ります。計画の値をまったく読めないときは `delivered_missing` が `unreadable` になり、計画便数は0ではなく「—」と読み、遅延の値は表示されたままです。
  - 走行キロ達成率は、運行率が出ているときだけ（形状データがないときは「—」）。
  - すべてのカードで共通の軸の遅延バー（`components/charts/delayAxis.ts` の `delayAxisMax`：6、12、18、24分のうち、最も遅れている事業者を収める最小の段階。5分に目印）。共通の遅延の段階（`delayRampVar()`）で塗ります。
  - 観測数。
  - 任意の印が二つ。`clamp_pct`（あり得ない、または丸めた読み取り）が1%を超えるときの琥珀色（`--error-fg`）の点と、フィードが最近報告していないときの「未更新」のバッジ（`network.stale_badge`）です。
  - URL で選んでいる事業者（ユーザー別の事業者はありません）は強調し、「表示中」の札を付けます。
- **定義メタデータのブロック**（`DefinitionMetaBlock`。カード一覧の上の、折りたたみの `<details>`）：各カードの定時率の元になる、定時・遅れの許容、計測点、重複の規則、除外のしきい値を、応答の `definition` フィールド（`pipeline/reports/definition.py`）から示します。この一覧には許容のクエリパラメータがないので、常に初期のプリセット `standard_m1_p5`（`pipeline/reports/comparability.py` の `BOARD_ON_TIME_WINDOW`：早発1分以内、遅れ5分以内）で数えます。事業者別の報告の `definition` ブロックと突き合わせて確かめられるよう、はっきり示しています。最後に、方式の版、一覧の事業者の集計が最後に変わった日、一覧の各事業者の時刻表（`docs/features/analysis-tab.md` が述べるとおり、保存データが対応づけられるものにはその内容のハッシュ付き）と観測の出典（保存データ、ライブ、記録なしを日数で）を、事業者名の下に範囲全体について並べ、そのあとに一覧の各事業者のフィードの品質（観測カバー率とあり得ない値の割合）を示します。後者は `api/routers/network.py` が、一覧自身の行から述べます（`pipeline/reports/network.py: board_feed_quality`）。
- **利用者数で重み付けした定時率の切り替え**：条件バーの下のチェックボックスです。現在の一覧の事業者のうち少なくとも一つに、手入力した利用者数の重みがあるときだけ表示します（`pipeline/reports/ridership.py`、`ridership_weights` テーブルが裏付け。このパイプラインには IC カードや APC の利用者数の出典がないので、重みは手で入力します）。チェックすると、重みを設定した事業者は、通常の定時率の代わりに利用者数で重み付けした定時率を、「（重み付け）」を添えて示します（各系統の寄与を重みでまとめるので、利用者の少ない系統の悪い成績は、どの系統も同じに数えるよりも、全体の割合を動かしません）。重みのない事業者は、切り替えにかかわらず通常の値のままです。どの事業者にも重みがないときは、チェックボックスはオフではなく、そもそも出しません。重み付けしない表示と同じになるだけの切り替えは、表示しないためです。

## 比較可能性の判定

`pipeline/reports/comparability.py: assess()` が、事業者と期間ごとに、一覧が順位を付けてよいか（`comparable`）を決め、そうでなければ最初に満たさなかった確認（`comparable_reason`）と、判定した値を返します。判定の入口はここ一つで、判定の前に、便 ID を時刻表と突き合わせられない方式の便数を捨てます。しきい値はそこの定数で、どれも境界を含み、応答の `comparability` として返すので、画面は、サーバーが適用した値を引用します。確認は決まった順に行います。

| 順 | 理由 | 満たさないとき | なぜか |
|---|---|---|---|
| 1 | `no_data` | 期間に観測がない | 比べるものがない |
| 2 | `coverage_unknown` | 取り込み方式の便 ID を時刻表の便 ID と突き合わせられない（できるのは `static_join` だけで、`aomori_regex` は自前で解析する）、観測した日を計画する時刻表がない、または計画を読めなかった | 観測カバー率を測れないので、値がサービスの大部分を裏付けていることを示すものがない |
| 3 | `coverage_low` | 観測カバー率が `MIN_COVERAGE_PCT`（70%）未満 | フィードの欠けが遅延のどんな傾向も隠しうるうえ、その偏りはフィードごとに違う |
| 4 | `ci_wide` | 定時率の区間の幅の半分が `MAX_CI_HALF_WIDTH_PP`（3ポイント）を超える | 区間が、隣り合う多くの事業者の割合の差より広くなるので、順位を付けても雑音を並べるだけになる |
| 5 | `clamp_high` | 表示どおり小数第1位までの `clamp_pct` が `MAX_CLAMP_PCT`（5%）を超える | あり得ない値をそれだけ出すフィードは、残した値も疑わしい |
| 6 | `predicted_basis` | 値の根拠が `PREDICTED_VALUE_BASES` にある。そこには定義の刻印の `VALUE_BASIS`（`feed_prediction`）が入っている | フィードの予測遅延は、車両が観測された通過とずれており、そのずれの大きさはフィードごとに違い、データの確認では見えないので、順位を付けるとフィードの予測の偏りを並べることになる（[予測の検証](prediction-validation.ja.md)） |

`predicted_basis` は最後なので、これに当たる事業者は、自分のデータについてはすべての確認を通っています。`PREDICTED_VALUE_BASES` は、順位を付ける根拠ではなく、付けない根拠の一覧なので、観測した通過から作る根拠は、それ以前の確認を通れば順位が付き、新しい予測の根拠はここに加える必要があります。系統の報告カード（[route-report-card.ja.md](route-report-card.ja.md)）は、系統自身の値についての理由だけを読み、根拠にかかわらず系統を評価します。

各行は、確認と同じ事実から導く事業者の `capability_tier`（`pipeline/reports/capability.py`）も持ちます。事業者の便 ID を時刻表と突き合わせられない、取り込み方式が任意のリアルタイム項目を扱えない、またはライブの項目収集の確認で項目がなかったときは `basic`、それ以外は `full` で、対応できるのに確認が失効した、または一度も行っていないフィードも `full` です。`basic` の行は「基本データ（定時性のみ）」と表示し、運行率と測れない観測カバー率は、パイプラインの理由を述べる代わりに、基本データには含まれないと述べます。事業者のカタログ（`GET /api/agencies`）は、事業者選択とすべての事業者のページ用に、同じ段階を返します。

各確認は、行が示す値を、表示どおりに丸めたものを読むので、事業者は行そのものから、順位が付かない理由を求められます。理由の行は値としきい値を示し、その根拠の値（観測と計画の便数を添えた観測カバー率、区間、あり得ない値の割合）は同じ行にあります。一覧は割合を小数第1位まで、0から遠いほうへ丸めて表示します（`frontend/src/utils/format.ts` の `roundTo`）。判定も `clamp_pct` を同じように丸めるので、5.04% は5.0%と表示されて通り、5.05% は5.1%と表示されて通りません。

- **観測カバー率**（`coverage_pct`）は、`observed_trips` ÷ `coverage_planned_trips` × 100 で、小数第1位までです。上限はなく、100%を超えるのは、フィードが時刻表にない便を報告したことを意味し、そのまま見えます。`observed_trips` は、時刻表が計画する日（計画便数が数えるのと同じ `planned_days`。`pipeline/reports/service_delivered.py`）の `agg_route_daily.trips_observed` の合計で、`coverage_planned_trips` は同じ日の計画の合計です。どちらも `coverage_through` までです。これは `comparability` と並べて要約に一度だけ返す値で（`pipeline/reports/network.py` の `coverage_through()`）、期間内に、一覧のいずれかの事業者に観測がある最新の日です。それより後の日は、まだだれの集計にも届いていない日で、期間の最後の日が、昇格と analyze を経るまでそうであるのと同じです。数えれば、すべてのフィードの観測カバー率が同じだけ下がります。その範囲の内側の欠けは、それを持つフィードに不利に数え、ほかの事業者より値が遅れているときの事業者自身の末尾の日も同じです。期間の終わりより前に区切るときは、一覧の下の注がその日を示します。`planned_trips` 自体は、期間全体にわたります。`observed_trips` と `coverage_planned_trips` は、便 ID を時刻表と突き合わせられないフィードと、計画を読めなかったときは `None` です。`coverage_through` までに計画がないときは、`coverage_planned_trips` が0、`observed_trips` が `None` です。そのどの場合も `coverage_pct` は `None` です。
- **定時率の区間**（`ci_low`/`ci_high`）は、`on_time_pct` の95%の Wilson 区間で、割合には停留所での出来事の割合を、標本の大きさには `observed_trips` を使います。一つの便の停留所は一緒に遅れ、独立した抽出ではないので、停留所での出来事を数えると、区間を数倍狭く主張することになるためです。上限と下限は外側へ、小数第1位に丸めます。便数がなければ区間はなく（`None`）、停留所での出来事の数から求めることはしません。計画した日の便数を、期間全体の割合に当てるので、時刻表が期間の一部しか計画しない事業者では、区間が広めに出ます。
- **`clamp_pct` がない**（範囲に `agg_feed_health` の行がない）ときは通します。analyze はこのテーブルを遅延の値と同じ実行で書くので、ないことはフィードについて何も言わないためです。

協議会向け報告は、その事業者一つの判定を、同じ日付のこの一覧自身のキャッシュされた結果（`compute_network_summary` のその行）から返すので、二つが食い違うことはありません。`docs/features/reports-tab.md` を参照してください。

### 一覧が補正するもの、しないもの

数値に異議のある事業者は、何を補正し、何を補正していないかを知る必要があります。

- **数えるもの**：期間内に報告された停留所での出来事で、フィードが各出来事に最後に送った値です（`latest_observation_per_stop_event`）。観測カバー率は、それらの報告が計画のどれだけを覆うかを、区間は、定時の割合が偶然でどれだけ動きうるかを示します。
- **数えるもの：早発**：定時は業界標準の幅なので、1分より早い発車は定時ではなく、早発する事業者は、時刻を守る事業者よりよく見えることはありません。定時の数と利用者数で重み付けしたものは、ヒストグラムを併合せず、各日の正確な列から読みます（`pipeline.histogram.on_time_count_sql`）。協議会向け報告と系統の表は、定時率の隣に早発の割合を示します。
- **補正しないもの：フィードの密度**：一つの便について、どの停留所を、どれだけの頻度で報告するかは、ベンダーや、その日をライブで取り込んだか保存データから取り込んだかで違います。区間は便を数えるので、密度で狭くなることはありませんが、定時率は、報告された停留所での出来事の割合のままです。
- **補正しないもの：余裕の置き方**：終点の前に回復の時間を置く時刻表は、途中の遅れと終点での早着を示し、均等に置く時刻表は、同じ運行でも定時に見えることがあります。
- **補正しないもの：値そのもの**は、事業者のフィードが各停留所について最後に伝えた遅延で、記録された発車ではなくベンダーのシステムの予測のことがあるので、予測の偏りが値に入ります。その偏りはフィードごとに違い、そのためこの一覧は、これらの値でどの事業者にも順位を付けません（`predicted_basis`）。[予測の検証](prediction-validation.ja.md)は、保存した VehiclePositions が示す通過に対して、その偏りを測ります。

判定は、ベンダーのプラットフォームや運行頻度で事業者を分けません。既定の並びは、比較できる事業者の中での遅延順のままです。

## リクエストの経路

| フロントエンドのフック（`frontend/src/api/hooks.ts`） | エンドポイント | データの出典 |
|---|---|---|
| `useNetworkSummary(ctx)`（`ctx.from`/`ctx.to` だけを使う） | `GET /api/network/summary?from=...&to=...`（`api/routers/network.py: network_summary`。このドキュメント群のほかのエンドポイントと違い、`/api/{agency_id}` の下にはありません） | `pipeline/reports/network.py: compute_network_summary()`。`samples`（重複を除いた観測数）と平均遅延・定時率は Postgres の `agg_route_daily_dist` から、`raw_samples`/`clamp_count`（フィードの状態）は `agg_feed_health` から得ます。鮮度（`is_stale`）は、各事業者の `agg_route_daily_dist` の最新日を、事業者ごとのライブの ClickHouse の `newest_filed_date_before` の確認（その読み取りが停留所での出来事を記録する最新の運行日。インデックスを使う読み取りが一回）と比べます。ライブの時刻を得られないときは、失敗にせず「更新が止まっていない」と扱います。これは `api/routers/map.py` の `today_route_summary` 自身の鮮度の try/except と同じ扱いです。`planned_trips`/`executed_trips`/`service_delivered_pct` は `pipeline/reports/service_delivered.py: compute_service_delivered_by_agency()` から得ます。計画便数は、日の数が保存されている日は Postgres の `planned_trips_daily` から、そうでなければ読み込み済みの `static_calendar`/`static_calendar_dates`/`static_trips`（各サービスの週の運行日に日付ごとの追加を足し、除外を引いたもの）から求めます。実行されなかった便は、事業者ごとに `pipeline.analyze.analyze()` が一度、ClickHouse の `updates` を `schedule_relationship_trip`/`schedule_relationship_stop` で走査して作る Postgres の集計 `agg_service_delivered_daily` から合計します。`covered_days`/`window_days` は、範囲の日のうち、保存済みか読み込み済みの時刻表による計画がある日の数で、三つが数える日はその日だけです。`executed_trips`/`service_delivered_pct` は、ライブで完全なリアルタイム項目の確認結果がない事業者（`pipeline/strategies/static_join.py` の `rt_field_coverage_confirmed_agencies()`。`ingest_strategy` が `static_join` であることも要件）、または静的な時刻表を読み込んでいない事業者では `None` で、`delivered_missing` がその理由（`no_plan`、`feed_cannot_report`、`feed_unverified`、読み込み自体に失敗したときは `unreadable`）を示します。`observed_trips`/`coverage_planned_trips` は同じ `compute_service_delivered_by_agency()` の読み取り（計画した日の `agg_route_daily` を、要約の `coverage_through` まで）から、`coverage_pct`/`ci_low`/`ci_high`/`comparable`/`comparable_reason` は `pipeline/reports/comparability.py` から得ます（[比較可能性の判定](#比較可能性の判定)を参照）。判定のしきい値は、応答の最上位の `comparability` です。`has_ridership_weights`/`weighted_on_time_pct` は `pipeline/reports/ridership.py: compute_ridership_weighted_on_time_by_agency()` から得ます。手入力した Postgres の `ridership_weights` テーブルを、`agg_route_daily_dist` の系統ごとの `on_time_count`/`samples` と結合して読みます。`ridership_weights` に行が一つもない事業者では、どちらも `False`/`None` です。 |
| `useAgencyTotals()`（事業者選択、`frontend/src/components/OnboardingGate.tsx`） | `GET /api/network/agency-totals`（`api/routers/network.py: agency_totals`、パラメータなし） | `pipeline/reports/network.py: compute_agency_totals()`。有効な事業者ごとの `agg_route_daily_dist` の最初と最後の日と、全期間にわたる `samples` の合計で、一覧の `samples` が範囲にわたって合計するのと同じ、重複を除いた観測数です。そこに行のない事業者と、削除した事業者はありません。応答の `definition` は、定時の幅を持たない `DefinitionMeta` で、一つの観測が何かを述べる重複と除外の規則だけを持ちます。事業者選択は各カードの期間と数を示し、その二つの規則は、ページの「データ最終日」の隣の「集計のしかた」の折りたたみに入っています。プロセス全体で5分間キャッシュし、一覧のキャッシュと一緒に消します（`invalidate_network_summary()`）。 |

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/NetworkTab.tsx` | ネットワークタブ：一覧の条件バーと、順位付きのカード一覧の描画 |
| `frontend/src/components/comparabilityReason.ts` | `unrankedReason()`：順位を付けない事業者の理由を言葉にします。協議会向け報告の比較のタイルと共有 |
| `frontend/src/tabs/CompareTab.tsx` | 比較の画面：この一覧と `compare_ranking` を切り替える `by` |
| `frontend/src/routes/legacyRedirects.tsx`（`RedirectNetworkToAgencyNetwork`） | `/network` だけの URL から `/agencies/{lastAgencyId}/compare?by=agencies` への転送（記憶した事業者がなければ `/`） |
| `frontend/src/styles/tokens.ts` | `delayRampVar()`：遅延バーを塗る共通の遅延の段階 |
| `frontend/src/api/hooks.ts` | `useNetworkSummary` と、事業者選択用の `useAgencyTotals` |

**バックエンド**

| ファイル | 役割 |
|---|---|
| `api/routers/network.py` | `GET /api/network/summary`、`GET /api/network/agency-totals` |
| `pipeline/reports/network.py` | `compute_network_summary()`（そのキャッシュした行は協議会向け報告の判定にも使う）、`compute_agency_totals()` |
| `pipeline/reports/comparability.py` | 比較可能性の判定：しきい値、観測カバー率、便数で数えた定時率の区間、`assess()` |
| `pipeline/reports/service_delivered.py` | `compute_service_delivered_by_agency()`：計画と実行の便数 |
| `pipeline/planned_trips.py` | 日ごとの計画便数の規則と、各日の数を `planned_trips_daily` に保存する処理 |
| `pipeline/reports/ridership.py` | `compute_ridership_weighted_on_time_by_agency()`：手入力の `ridership_weights` テーブルと、それが動かす重み付きの定時率 |
| `api/clickhouse.py` | `newest_filed_date_before_by_agency`：事業者ごとのライブの鮮度の確認 |
| `pipeline/analyze.py` | このタブが読む集計 `agg_route_daily_dist`、`agg_feed_health`、`agg_service_delivered_daily` を作る |
| `db/migrations/0035_ridership_weights.up.sql` | `ridership_weights` テーブル（事業者の既定の重みまたは系統ごとの重みの行） |

## 手作業で確かめる方法

**自動テスト：**

- バックエンド：`tests/api/test_network.py`、`tests/unit/test_comparability.py`、`tests/pipeline/test_service_delivered.py`（観測した便数と観測カバー率の上限）。
- フロントエンド：`frontend/src/tabs/NetworkTab.test.tsx`、`frontend/src/routes/legacyRedirects.test.tsx`、`frontend/src/tabs/destinationTabs.test.tsx`（比較の `by` の切り替え）。

**手作業の確認**（`make serve` + `make frontend-dev`）：

1. `make bootstrap && make serve`（と `make frontend-dev`）。意味のある順位を見るには、少なくとも二つの事業者のデータを読み込んで分析します。`make fetch-ingest`（または `ingest_live` の前に `make load_static`）のあと、事業者ごとに `make analyze` を実行します。事業者が一つでもカードは一枚出ますが、比較はありません。
2. レールの「比較」をクリックし、「事業者どうし」ボタンを押すと、URL は `/agencies/:agencyId/compare?by=agencies` になります。
3. 先頭に「順位を付けない事業者」の区切りが出て、その下にデータのある事業者が名前順に、それぞれの理由とともに並び、現在の事業者のカードが強調されて「表示中」の札が付くことを確かめます。データがすべての確認を通る事業者は、その値がフィードの予測遅延であると読みます。期間に観測のない事業者は一覧の後の一行に名前が並び、その下の根拠の一行が事業者の数、観測の回数と期間を示します。期間が短い（数日）と、小さい事業者は、たいてい代わりに `ci_wide` になります。
4. 別の事業者の名前をクリックします。その事業者のライブの画面へ移り、URL が明示するパラメータから `routes` と `stop` を除いたものを引き継ぐはずです。期間が初期値のままなら、リンクに `from`/`to` は付きません。
5. 開始日・終了日の選択を変えます。URL の `from`/`to` が更新され、一覧全体が再取得されて順位が付け直されるはずです（注：値は、ほかの画面で使う曜日・サービス・時間帯・系統の絞り込みを、設計上、反映**しません**）。
6. 異常値の割合が1%を超える事業者、またはフィードが更新されていない事業者があれば、そのカードに琥珀色の点と「未更新」のバッジが出るはずです。バッジにカーソルを合わせると、ツールチップの文が出ます。
7. `/network` だけの URL を直接開きます。すぐに `/agencies/{lastKnownAgencyId}/compare?by=agencies` へ転送されるはずです。
8. どの事業者にも `ridership_weights` の行がなければ、「利用者数で重み付け」のチェックボックスはまったく出ません。この手順には、`make serve` が使い捨てのデータベース（開発用のものは使わない）を読んでいる必要があります。開発用のデータベースしかなければ、この手順は飛ばします。そのデータベースで、一つの事業者に行を追加し（例：`INSERT INTO ridership_weights (agency_id, route_code, weight) VALUES
   (1, NULL, 5)`）、再読み込みすると、チェックボックスが現れ、チェックするとその事業者の定時率が、利用者数で重み付けした値（「（重み付け）」付き）に替わり、ほかの事業者の値は変わらないはずです。

## i18n

- フロントエンドの文字列は、`frontend/src/i18n/locales/{ja,en}.json` の `network.*` の名前空間にあります（キーの対応は `npm run lint:i18n` で CI が検査します）。その他、観測カバー率の行に使う共通の `common.date_range` の文字列（`frontend/src/utils/format.ts` の `formatDateRange()` 経由）があります。
