# 事業者比較

[English](network-tab.md) | 日本語

事業者比較は、ひとつの期間について全事業者を並べる一覧です。観測カバー率、データ量、値の種類が順位を裏付ける事業者だけに順位を付けます。ほかの事業者は名前順に並べ、順位を付けない理由を添えます。

一覧がいま持つ値は、どれもフィードの予測遅延です。判定は予測遅延に順位を付けません。そのため、観測した通過から作る値ができるまで、すべての事業者を順位なしで載せます。

## 画面への入り方

- **経路:** 比較 ▸ 事業者どうし。URL は `/agencies/:agencyId/compare?by=agencies` です。`frontend/src/tabs/CompareTab.tsx` が `by` で切り替えます。`by=agencies` なら `frontend/src/tabs/NetworkTab.tsx` を出し、それ以外の値なら `compare_ranking` レポートを出します。
- **古い URL:** 以前のネットワーク画面と旧分析画面の比較の URL は、ここへ転送します（`frontend/src/main.tsx`、`frontend/src/routes/legacyRedirects.tsx`）。
- **期間だけを使います:** エンドポイントが読むのは範囲の `from`/`to` だけで、`scope_applied` もそう返します。曜日、ダイヤ、時間帯、系統、停留所、方向、定時の基準は数値を変えません。範囲のバーはこれらを薄く表示し、使う画面のために URL に残します。

## 一覧に出るもの

- **順位付きのカード:** 期間内に観測がある事業者ごとに 1 枚です。比較できる事業者を先に、平均遅延の大きい順に並べます。データが止まった事業者は、更新が続く事業者の後ろに置きます。
- **順位を付けない事業者:** 「順位を付けない事業者」の区切りの下に、残りの事業者を名前順（事業者の選択画面と同じ日本語の照合順）に並べます。カードごとに、理由を言葉で示し、満たさなかった数値と基準を添えます。たとえば「観測カバー率 41.0%（70%未満）」です。API は行を `agency_id` の順に返し、遅延では並べません。並べ替えはクライアントがします。
- **観測のない事業者:** 期間内に観測がない事業者にはカードを出しません。一覧の後ろの 1 行にまとめて載せ、それぞれをライブ画面へリンクします。
- **根拠の行:** 一覧の下に、値のある事業者の数、その値の基となる観測数（各事業者の `samples` の合計）、期間、順位を付ける条件を一度だけ示します。
- **止まった事業者:** 事業者の選択画面と同じ規則です（`frontend/src/components/agencyDirectory.ts` の `hasStopped`）。行の `data_to` が一覧で最も新しい `data_to` より 3 日以上古いと、「{日付}を最後に更新なし」と表示します。
- **事業者へのリンク:** カードの事業者名は、その事業者のライブ画面を開きます。リンクには URL に明示した範囲の指定だけを渡します。そのため、既定の期間は日々進みます。`routes` と `stop` は渡しません。これらはひとつの事業者のコードを指すからです。
- **強調:** URL の事業者を強調し、「表示中」の印を付けます。ユーザーごとの事業者はありません。

カードには次のものを出します。

- 平均遅延と定時率。定時率の下に 95% 信頼区間を出します。便数がないとき、また利用者数で重み付けした表示では、区間を出しません。区間は重み付けした値を表さないからです。
- 観測カバー率。たとえば「観測カバー率 90.0%（計画1,000便中900便）」です。測れないときは「—」です。
- 期間の計画便数（`planned_trips`）。読み込み中の時刻表の `planned_trip_count` ではありません。期間の一部の日にしか時刻表の計画がないときは「時刻表に計画があるN/M日分」と添えます。脚注で、計画にもとづく数値はどれもその日だけを数えると示します。
- 運行率（実際に走った便 ÷ 計画便）。値がないときは「—」と `delivered_missing` の理由を出します。誤解を招く 100% は出しません。
- 走行キロ達成率。運行率があるときだけ出します。経路の形状データがなければ「—」です。
- 全カードで共通の軸を使う遅延のバーと、観測数。
- `clamp_pct` が 1% を超えるときの点。フィードが最近届いていないとき（`is_stale`）の「未更新」の印。

`delivered_missing` の値:

| 値 | 意味 |
|---|---|
| `no_plan` | 期間内に便を計画する時刻表がありません。 |
| `feed_cannot_report` | 取り込み方式が、走らなかった便を伝えられません。 |
| `feed_unverified` | RT フィールドのカバレッジ判定で、有効で完全な確認がまだありません。 |
| `feed_reports_no_cancellations` | 期間内にも、期間の終わりまでの 90 日間にも、走らなかった便をフィードが伝えていません。この場合、何が走っても運行率は 100% になります。確認には Postgres の `agg_service_delivered_daily` を読みます。 |
| `unreadable` | 計画の数値を読めませんでした。計画便数は 0 ではなく「—」と表示し、遅延の数値は出します。 |

**集計のしかた:** 一覧の上に、折りたたんだ `DefinitionMetaBlock` を置きます。応答の `definition` から、定時の基準と、すべてのカードに共通の規則を示します。

- 一覧には定時の基準のパラメータがありません。いつも既定のプリセット `standard_m1_p5`（`pipeline/reports/comparability.py` の `BOARD_ON_TIME_WINDOW`）で数えます。事業者ごとのレポートと照らし合わせられるように、それを明示します。
- このブロックには、方法のバージョン、載っている事業者の集計が最後に変わった日、期間中の各事業者の時刻表と観測の取得元、各事業者のフィード品質（`pipeline/reports/network.py` の `board_feed_quality`）も出します。

**利用者数で重み付け:** 範囲のバーの下にあるチェックボックスです。

- 重みは `ridership_weights` に手で入力します。事業者全体の既定値か、系統ごとの値です。IC カードや APC のデータは取り込んでいません。
- チェックすると、重みのある事業者は重み付けした定時率を「（重み付け）」と添えて出します。系統ごとに重みで数えるので、利用の少ない系統の成績は見出しの値をあまり動かしません。重みのない事業者は通常の値のままです。
- 載っている事業者のどれにも重みがなければ、チェックボックスを出しません。出しても同じ表示にしかならないからです。

## 比較可能性の判定

条件、その順序、基準の値は、方法論の 1 か所で定義しています（[比較の条件](../methodology.md#比較の条件)）。この節では、コードがそれをどう当てはめるかを説明します。

判定の入口は `pipeline/reports/comparability.py` の `assess()` だけです。事業者と期間ごとに、`comparable`、最初に満たさなかった条件を `comparable_reason` として、判定に使った数値とあわせて返します。`COMPARABLE_INGEST_STRATEGIES` にない取り込み方式の便数は、何かを計算する前に捨てます。

| 順序 | `comparable_reason` | コード上の規則 |
|---|---|---|
| 1 | `no_data` | 期間内に観測がない |
| 2 | `coverage_unknown` | 便を時刻表と照合できない、観測した日に時刻表の計画がない、または計画を読めなかった |
| 3 | `coverage_low` | `coverage_pct` が `MIN_COVERAGE_PCT` 未満 |
| 4 | `ci_wide` | 区間の半幅が `MAX_CI_HALF_WIDTH_PP` を超える |
| 5 | `clamp_high` | `clamp_pct` が `MAX_CLAMP_PCT` を超える |
| 6 | `predicted_basis` | 値の基準が `PREDICTED_VALUE_BASES` に入っている |

- **応答の基準値:** サマリーは基準の値を `comparability` として返します。画面は、サーバーが当てはめた値をそのまま示します。
- **予測の基準:** `PREDICTED_VALUE_BASES` は、順位を付ける基準ではなく、順位を付けない基準の一覧です。中身は定義の `VALUE_BASIS`（`feed_prediction`）です。観測した通過から作る基準は、それより前の条件を満たせばすぐに順位が付きます。新しい予測の基準は、ここに足す必要があります。予測に順位を付けない理由は[予測の検証](prediction-validation.ja.md)にあります。
- **ほかの読み手:** 系統の成績表（[route-report-card.ja.md](route-report-card.ja.md)）は、系統自身の数値に関わる理由だけを読みます。値の基準にかかわらず系統を評価します。協議会レポートは、同じ日付についてこの一覧がキャッシュした `compute_network_summary` の行から、その事業者の判定を取ります。そのため、両者の判定は食い違いません（`docs/features/reports-tab.md`）。

**データの段階:** 各行は `capability_tier`（`pipeline/reports/capability.py`）を持ちます。判定と同じ事実から導きます。

- `basic`: 便を時刻表と照合できない、取り込み方式が RT の任意フィールドを運べない、または有効な RT フィールドのカバレッジ判定でそれらが欠けていた場合です。
- `full`: それ以外です。運べる配信で、判定が期限切れのものや、まだ一度も判定していないものも含みます。
- `basic` の行には「基本データ（定時性のみ）」と表示します。運行率と観測カバー率は、処理の状態ではなく、基本データに含まれないことを示します。`GET /api/agencies` も同じ段階を返し、事業者の選択画面と各事業者の画面で使います。

**表示どおりに丸めます:** 判定の前に、コードが各数値をどう丸めるかです。

- 一覧は割合を小数第 1 位まで、0.5 は 0 から遠い側へ丸めて表示します（`frontend/src/utils/format.ts` の `roundTo`、判定側の `tenth_as_printed`）。`clamp_pct` は小数第 2 位まで計算し、小数第 1 位で判定します。5.04% は 5.0% と表示して通り、5.05% は 5.1% と表示して通りません。
- 区間の半幅は小数第 1 位へ切り上げます（`ci_half_width_as_printed`）。そのため、判定が広すぎるとした区間が、基準ちょうどの値で表示されることはありません。

**観測カバー率**（`coverage_pct`）は `observed_trips` ÷ `coverage_planned_trips` × 100 で、小数第 1 位までです。

- 上限は付けません。100% を超えるのは、時刻表にない便をフィードが伝えた場合です。それも見えるようにしておきます。
- `observed_trips` は、時刻表に計画がある日の `agg_route_daily.trips_observed` の合計です。`coverage_planned_trips` は、同じ日の計画便の合計です（`pipeline/reports/service_delivered.py`）。
- どちらも `coverage_through`（`pipeline/reports/network.py`）で止めます。この日付は、サマリーの `comparability` の隣に一度だけ返します。一覧のいずれかの事業者に、期間内で観測がある最新の日です。それより後の日は、まだどの事業者の集計も届いていない日です。数えると、すべてのフィードのカバー率が同じように下がります。
- この範囲の途中の欠けは、その事業者のカバー率を下げます。ほかの事業者より遅れた事業者の、末尾の日も同じです。`coverage_through` が期間の終わりより前なら、脚注でその日付を示します。
- `planned_trips` は期間全体を数えたままです。
- 便を照合できないフィードと、計画を読めなかった場合、`observed_trips` と `coverage_planned_trips` は null です。`coverage_through` までに計画がなければ、`coverage_planned_trips` は 0、`observed_trips` は null です。どの場合も `coverage_pct` は null です。

**定時率の区間**（`ci_low`/`ci_high`）は、`on_time_pct` の 95% Wilson 区間です。

- 割合には停留所の観測の割合を使い、標本の大きさには `observed_trips` を使います。同じ便の停留所は一緒に遅れるので、独立した標本ではありません。停留所の観測数で数えると、区間を何倍も狭く見積もってしまいます。
- 上下の端は、外側へ小数第 1 位まで丸めます。
- 便数がなければ区間はありません（null）。停留所の観測数から計算することはしません。
- 期間の一部にしか時刻表の計画がない事業者では、計画のある日の便数を期間全体の割合に当てるので、区間は広めになります。

**`clamp_pct` がない場合**（期間内に `agg_feed_health` の行がない場合）は、条件を満たすものとします。analyze は遅延の数値と同じ実行でこの表を書くので、行がないことはフィードについて何も示しません。

### 一覧が補正するもの、しないもの

数値に異議がある事業者向けの整理です。

- **数えるもの:** 期間内に伝えられた停留所の到着・出発です。ひとつの停留所の出来事は、フィードが最後に送った値で数えます（`latest_observation_per_stop_event`）。観測カバー率は、それが計画のどれだけを覆うかを示します。区間は、定時率が偶然でどれだけ動きうるかを示します。
- **数えるもの（早発）:** 1 分を超える早発は定時に入りません。そのため、早く走る事業者が、時刻どおりに走る事業者より良く見えることはありません。定時の数は各日の正確な列から取り（`pipeline.histogram.on_time_count_sql`）、ヒストグラムを合成しません。
- **補正しないもの（配信の密度）:** 1 便あたりに伝える停留所の数や頻度は、ベンダーによって、またその日がライブか過去データかによって違います。区間は便数で数えるので密度で狭まりません。それでも定時率は、伝えられた停留所の観測の割合のままです。
- **補正しないもの（余裕時分の置き方）:** 終点の手前に余裕時分を置く時刻表では、途中で遅れ、終点で早く着くように見えます。余裕を均等に配る時刻表では、同じ運行でも定時に見えることがあります。
- **補正しないもの（値そのもの）:** 数値は、各停留所についてフィードが最後に伝えた遅延です。記録した出発ではなく、ベンダーの予測のことがあります。そのずれはフィードごとに違います。そのため、判定はこの値ではどの事業者にも順位を付けません（`predicted_basis`）。

判定は、ベンダーの基盤や運行頻度で事業者を分けません。比較できる事業者の中では、遅延の順に並べます。

## リクエストの経路

| フロントエンドのフック（`frontend/src/api/hooks.ts`） | エンドポイント | 読むもの |
|---|---|---|
| `useNetworkSummary(ctx)` | `GET /api/network/summary?from=&to=` | `compute_network_summary()`: 遅延、定時、`samples` は `agg_route_daily_dist`、フィードの状態は `agg_feed_health`、計画便と運行便は `compute_service_delivered_by_agency()`、判定は `assess()`、重み付けした定時率は `compute_ridership_weighted_on_time_by_agency()` から読みます。 |
| `useAgencyTotals(enabled)` | `GET /api/network/agency-totals` | `compute_agency_totals()`: 稼働中の各事業者について、`agg_route_daily_dist` の最初と最後の日付と、全期間の `samples` を読みます。事業者の選択画面で使います。 |

- どちらのルートも `api/routers/network.py` にあります。一覧は全事業者にまたがるので、`/api/{agency_id}` の下には置きません。
- **計画便数:** 日ごとに、記録した値があれば `planned_trips_daily` から、なければ読み込み中の時刻表から数えます（`pipeline/planned_trips.py`）。`covered_days`/`window_days` は計画がある日を数えます。計画便、運行便、観測カバー率が数えるのは、その日だけです。
- **走らなかった便**は `agg_service_delivered_daily` から合計します。この表は、analyze が ClickHouse の `updates` を読んで作ります。
- **鮮度:** `is_stale` は、各事業者の `agg_route_daily_dist` の最新日を、事業者ごとの ClickHouse の確認（`api/clickhouse.py` の `newest_filed_date_before_by_agency`）と比べます。確認に失敗したときは未更新ではないとみなし、一覧は失敗させません。
- **事業者の合計の定義**は、定時の基準を持たない `DefinitionMeta` です。観測 1 件とは何かを決める、重複の除き方と除外の規則だけを持ちます。
- **キャッシュ:** サマリーと合計は、プロセスごとに 5 分間キャッシュします。事業者の行や利用者数の重みに書き込むと、`invalidate_network_summary()` が両方を消します。
- **利用者数の重み:** `ridership_weights` の行がない事業者は、`has_ridership_weights` が false、`weighted_on_time_pct` が null です。

## コードの場所

- `frontend/src/tabs/NetworkTab.tsx`: 一覧そのものです。
- `frontend/src/components/comparabilityReason.ts`: 順位を付けない事業者の理由を言葉にします。協議会レポートと共有します。
- `api/routers/network.py`: 2 つのエンドポイントです。
- `pipeline/reports/network.py`: `compute_network_summary()`、`compute_agency_totals()` とキャッシュです。
- `pipeline/reports/comparability.py`: 判定、基準の値、観測カバー率、便数で数える区間です。
- `pipeline/reports/service_delivered.py`: 計画便と運行便、`delivered_missing` です。

文言は `frontend/src/i18n/locales/{ja,en}.json` の `network.*` にあります。データの段階の表示は `capability.basic.label` です。

## 手作業で確かめる方法

- **バックエンドのテスト:** `tests/api/test_network.py`、`tests/unit/test_comparability.py`、`tests/pipeline/test_service_delivered.py`（観測便数とカバー率の範囲）。
- **フロントエンドのテスト:** `frontend/src/tabs/NetworkTab.test.tsx`、`frontend/src/routes/legacyRedirects.test.tsx`、`frontend/src/tabs/destinationTabs.test.tsx`（比較の `by` の切り替え）。
- **手で確かめる**（`make serve` と `make frontend-dev`。analyze 済みの事業者が 2 つ以上あること）:
  1. 比較を開き、事業者どうしを選びます。URL は `/agencies/:agencyId/compare?by=agencies` です。
  2. 最初に「順位を付けない事業者」の区切りがあり、その下にデータのある事業者が名前順に理由つきで並びます。いまの事業者には「表示中」が付きます。自分のデータでどの条件も満たす事業者には、値がフィードの予測遅延だという理由が出ます。期間が短いと、小さな事業者にはたいてい `ci_wide` が先に出ます。
  3. 期間を変えます。一覧を読み直します。ほかの範囲の指定では数値は変わりません。
  4. 「利用者数で重み付け」のチェックボックスは、`ridership_weights` の行がある事業者がいるときだけ出ます。行を足すのは使い捨てのデータベースだけにし、開発用のデータベースには足しません。
