# 概況タブ（Overview）

[English](overview-tab.md) | 日本語

雑誌の巻頭ページのように「事業者の調子はどうか」を伝える着地画面です。1 回のリクエストで、見出しの増減、集中度と変化の大きい系統、最も遅れる時間帯、日種別の比較を返します。別の画面が受け持つ問い（どの系統か、どの時間帯か、平日と休日の違い、推移）は、ここでは短い形で示し、スコープを引き継いだままその画面へのリンクを置きます。

この画面は期間のまとめを見るもので、リアルタイムの画面ではありません。レールの最初の行き先である概況がこの画面で、レールのライブがリアルタイムの地図を開きます（`docs/features/map-tab.md`（英語）を参照。`/map` は `live` へ転送されます）。

## 開き方

- ルート: 概況、`/agencies/:agencyId/pulse`。`OverviewTab` を直接描画します（`frontend/src/routes/lazyTabs.ts` 経由の `React.lazy` で読み込みます）。既定の着地先で、`agencies/:agencyId` だけの URL（`frontend/src/main.tsx` の `<Navigate to="pulse" replace />`）と、初回または記憶済みの事業者選択（`frontend/src/components/OnboardingGate.tsx`）のどちらもここへ着きます。`/agencies/:agencyId/analysis`、`analysis/overview`、`analysis/predict`、`period-overview` の各 URL は、クエリ文字列を保ったままここへ転送されます（`frontend/src/routes/legacyRedirects.tsx`）。
- レールのリンク: 概況の項目。`frontend/src/components/sidebarNavItems.ts` の `SIDEBAR_NAV_ITEMS` の先頭です（`nav.pulse`、「Pulse」／「概況」）。スマートフォンでは、概況が下部タブの先頭で、路線、時間、レポートが続き、最後にその他が並びます。
- 最上位のコンポーネント: `frontend/src/tabs/OverviewTab.tsx`。集中度モーダルが開いているか（`OpenCard` の状態）を持ちます。絞り込みは共有の `useScope` から来ます。

ユーザーに見えるもの、できること:

- **スコープバー** — `frontend/src/components/scope/ScopeBar.tsx` が共有スコープをラベル付きの条件の並びで表示します（`analysis-tab.md` の「The scope bar」節を参照）。`useOverviewSummary` の `scope_applied` が未使用とした条件は、既定値と異なる場合に灰色で表示されます。
- **初回のツアー** — `frontend/src/components/FirstRunTour.tsx`。操作ではなく意味を説明する 3 つのステップです。1 件の遅延とは何か（見出しの数値上）、定時とは何か（路線での定時率へのポインタ上。概況自体は定時の幅を適用しないため、路線へのリンクが持つ定時の幅から文言を作ります）、この画面が何を数えているか（スコープバー上）。`OverviewTab` は数値を描画する分岐の内側でツアーを組み込むので、ツアーがあるときは必ず全ての錨（`data-tour="pulse-*"`）が存在します。完了、×、Escape のいずれかで `transit.pulseTourSeen`（`frontend/src/api/tourSeen.ts`）を保存します。「後で」は、その訪問中だけ閉じます。
- **その場の定義** — 平均遅延の定義と根拠が数値の下に表示され、末尾にマニュアルの遅延の数値の節へのリンクが付きます。ほかでは `frontend/src/components/overview/MetricDefinition.tsx` が、各ファクトカードの横（操作の内側ではなく横）と「確認が必要な系統」の見出しに ⓘ のポップオーバー（`InsightHint`）を置きます。ユーザーマニュアルと整合する 1〜2 文の定義と、マニュアルの該当節へのリンクです。どちらのリンクも `overview/manualHref.ts`（`help.anchor.*`、ロケールごと）で解決され、`frontend/src/i18n/manualAnchors.test.tsx` が各リンクを見出しの id に結び付けます。
- **空の状態** — 現在の範囲で、事業者の観測が 0 件、集中度の系統が 0 件、サービス別の内訳が空のとき、`frontend/src/components/EmptyState.tsx` を表示します（`OverviewTab.tsx` の `hasAnyData`。`movers` と `peak_hour` はこの判定に含めません。理由は `OverviewTab.tsx` のインラインコメントを参照）。2 つの形があります。一度もデータを収集していない事業者（`latest_data_date` がない。`overview.never_collected`）には別の事業者を案内し、それ以外の空の範囲には、絞り込みで何も残らない理由と、それぞれの回復方法を添えた汎用のメッセージ（`overview.empty`）を表示します。
- **全幅の 3 段** — `frontend/src/components/OverviewHeroRow.tsx` が最初の 2 段を描画し、各数値は 1 度しか現れません。
  - 1 段目の上に判定ブロックがあります。見出しを過去 90 日の基準と比べて判定する要約文（`storyVerdict`）、最新日の位置づけの注記（`latestDayStanding`。その日にかかる注釈があれば名前を添えます）、定時率へのポインタ（`on_time` で並べた路線へのリンク。`data-tour="pulse-on-time"`）です。
  - 1 段目は、数値カードと推移カードが横に並びます。数値カードは、スコープ期間（データのある最終日まで）の見出しの平均遅延、1 行だけの比較（下の過去 90 日の基準）、数値の背後に何も描かない表示、数値の定義と根拠を述べる文（「データのある D 日・N 件の観測に基づきます。」）、マニュアルへのリンクを持ちます。要約文は同じ比較を判定するので、見出しと要約文は 1 つの基準を共有します。推移カード「日ごとの平均遅延」は、日ごとの平均を、期間の平均の線とともに描き、期間のスコープのまま時間の `trend` レポートを開く「推移を「時間」で見る →」リンクを持ちます。推移と曜日×時間帯の表示は、そちらで全体が描かれます。データのある日が 2 日未満だと線を引けないので、推移カードを省き、リンクを数値カードへ移します。
  - 2 段目は、積み重ねた 2 つのファクトカード、つまり最も遅れる時間帯（これも時間へリンクします）と遅れた系統の数（路線へのリンクではなく、下の「確認が必要な系統」までスクロールして焦点を当てるボタン）、続いて日種別の内訳と集中度カードです。
  - 3 段目は、下記の「確認が必要な系統」です。

  遅れた系統の数を含め、ファクトの値はすべて墨色で表示します。見出しにはフィードの状態を表示しません。データがどれだけ新しいかを述べる場所は、シェルのストリップにある `DataFreshness` だけです。
- **期間は 1 度だけ述べます。** 期間はスコープバーが示します。タイトルの下の行は、期間ではなくこの画面の問いを述べ、どのカードも期間を繰り返しません。カードが窓を名指しするのは、窓が異なるときだけです。見出しのデータのある最終日が期間の終わりより前にあるとき、根拠の文、遅れた系統のファクト、「確認が必要な系統」のタイトルが、それぞれどの窓を対象とするかを述べます。スコープの絞り込み（サービスや曜日の絞り込み）がその窓の中で除外した日は、範囲として示さず、根拠の文の中で数えます。API の直前の窓との基準（`baseline_avg_min`、`delta_*`）はペイロードに残りますが、どの画面にも表示しません。
- **過去 90 日の基準** — `frontend/src/components/overview/HeadlineReference.tsx`。見出しの数値の下に置きます。同じスコープのもと、期間の前日までの 90 日間について見出しと同じ数値を求め、その事業者のふだんの水準として示し、期間が良い・同程度・悪いのどれかを判定する中立のチップを添えます。チップは要約文の許容幅（`frontend/src/components/overview/storySentence.ts` の `FLAT_MAX_DELTA_MIN` と `FLAT_MAX_DELTA_PCT`。0.1 分未満または 5% 未満）に従い、どちらかの平均が 0 分を下回るときは判定しません（その場合、低いほど良いとは言えないためです）。これが唯一の基準で、要約文の分岐と数値もここから来ます。基準が見送られたときは、その理由を基準の行に述べ、要約文もチップも出しません。基準が欠けているときは基準の行を出しません。平均が負の値と並ぶ基準の数値では、要約文もチップも出しません。
  - 次の場合、数値は理由を添えて見送ります。スコープが選ぶ窓の日のうち、フィードにデータがある日が 5 分の 4 に満たないとき（`insufficient_days`。新しい事業者や長い停止）、観測数が 100 に満たないとき（`insufficient_samples`）、何も観測されていないとき（`no_data`）、系統の絞り込みを伴う時間帯指定のとき（`not_aggregated`。日付と時間ごとの系統の出発を持つ集計がないため。何かを読む前に決まります）。カバー率は、フィードを収集した日を数え、スコープの系統が運行した日は数えません。
  - サービスの絞り込みは、基準の窓だけで解決します。各日付は、その時点で事業者のカレンダーが走らせていたダイヤに分類されます。窓と期間のあいだにカレンダーが週末ダイヤを変えた場合、土曜のような絞り込みは、両者で異なる日種別の集合を選ぶことがあります。
  - ファクトカードと集中度カードは基準を持ちません。母集団（観測数の下限を超えた系統）や集中度の広がりは窓の長さで変わるので、90 日の値は期間の値と同じ統計量ではないためです。
  - 窓と見送りの規則は `pipeline/reports/reference.py` にあり、路線の各系統ごとの基準と系統ページも同じものを読みます（`analysis-tab.md` ▸ The Routes table ▸ Trailing reference）。
- **確認が必要な系統** — `frontend/src/components/overview/RoutesPreview.tsx`。路線テーブルそのものの先頭 5 行（`route_table`、平均遅延の大きい順）を、見出しの窓と画面の絞り込みのもとで `ReportTable` が描きます。同じスコープと並び順で路線テーブルを開くリンクが付きます。プレビューとテーブルは同じリクエストの形なので、同じ系統を同じ数値で並べます。「どの系統が最悪か」の置き場は路線テーブルです（`docs/features/analysis-tab.md` ▸ The Routes table）。
- **系統名を 1 つの列にそろえる** — 集中度バーの各行は、1 つの CSS グリッド（`.ov-pareto-list`）を共有し、`RouteLabel` の `plateColumn` 形式へサブグリッドとして渡します。これにより、プレートのトラックは一覧中で最も幅の広いプレートに合い、プレートの有無にかかわらず名前が 1 つの列から始まります。スマートフォンでは、名前を 1 行に単独で置き、バーと割合をその下に置きます。サブグリッドに対応しないブラウザでは、`frontend/src/styles/overview.css` の `@supports not (grid-template-columns: subgrid)` ブロックにより、各行が自分の列を持つ表示に戻ります。
- **すべての系統に共通の表記規則** — 系統に名前を付けるのは `frontend/src/api/routeDisplayName.ts`、`frontend/src/api/useRouteNames.ts`、`RouteLabel` だけです。数字を含む 1〜6 文字の短い公開コード、または 1〜3 文字の大文字（「K」）がプレートです。ほかに区別するものがない系統（終点、次に行先表示）は、route_code を運行区間の横に「（ID {{code}}）」として付けます。静的な routes に存在しない系統は、フル表記のラベルでは「名称未登録の系統」の下に「ID {{id}}」、簡略または 1 行のラベルでは「名称未登録の系統（ID {{id}}）」と表示され、名前で並べる一覧では、名前のある系統の後に置かれます。
- **2 段目のモジュール** — ファクトカードの横にある 2 つのモジュールで、データがあれば常に表示されます。
  - `frontend/src/components/ConcentrationBar.tsx` — 「どの系統が遅延の大半を占めるか」を示すパレート型のバー（カードは 5 件を表示し、クリックすると `frontend/src/components/OverviewModal.tsx` が上位 20 件、ローレンツ曲線の重ね描き、定義（割合に含めない系統を含む）とともに開きます）と、悪化・改善した系統（movers）の一覧です。期間の遅延の合計に占める割合で系統を並べますが、路線テーブルにはこの並び替えがないので、リンクにせずここに置きます。バーは 1 つの中立の色です。分ではなく遅延の割合を示すので、遅延の色の段階は使いません。割合を表示するのはこのカードだけです。スクロールで視界に入ると動いて現れる `frontend/src/components/overview/RevealSection.tsx` で包まれた、唯一のセクションです。
  - `frontend/src/components/ServiceSplit.tsx` — 期間の日種別を比べる 1 文（最も遅い日種別と最も速い日種別）、共通の軸上に日種別ごとのバーと、その横に平均値を置く表示（`ov-pareto` パターン。データがなければ「データ不足」または「データなし」と表示し、バーは描きません）、期間のスコープのまま、平日と休日の問いを系統ごとに比べる日種別・事業者の比較（`compare?by=periods`）へのリンクです。各日付は、その日に事業者のカレンダーが走らせるダイヤの区分に分類します（`pipeline/day_types.py`。`calendar.txt` の曜日フラグと `calendar_dates.txt` の例外を、運行本数の多数決で決めます。カレンダーが何も言わないときは、土曜・日曜または祝日・平日）。観測自体の `service_type` には分類しません。土日が共通の 1 つのダイヤを持つフィードは 平日 / 土日祝 に、それ以外は 平日 / 土曜 / 日祝 に分けます。3 日未満、または 1,000 観測未満の日種別は `insufficient` として、比較から外します。日種別は、ペイロードごとに 1 度、範囲と、範囲と同じ幅の基準および movers の 4 週間のスパークラインが読む、範囲より前の日々にわたって解決します。サービスの絞り込みも同じ解決を使うので、フィードが週末ダイヤを変えている場合は、その全体の期間が内訳を決めます。90 日の基準は、自分の窓を別に解決するので、基準のために遡っても期間の内訳は動きません。

## リクエストの経路

| フロントエンドのフック（`frontend/src/api/hooks.ts`） | エンドポイント | データの出どころ |
|---|---|---|
| `useOverviewSummary(agencyId, ctx)` | `GET /api/{agency_id}/overview/summary`（`api/routers/overview.py: overview_summary`） | `pipeline/reports/overview.py: compute_overview_summary()` — 見出し、movers、集中度、遅れた系統の数（`top_delayed`）、サービス別の内訳は、`ctx.time_band == "all"` のとき、事前計算された `agg_daily_trend` を使う速い経路を通ります。`time_band` で絞ったリクエストは、すべての数値を、1 つの共通の粒度から導きます。その粒度は `agg_route_band_daily`（各系統の日・帯ごとの出発）と `agg_hour_daily` から読み（`_fetch_band_aggregate`）、`updates` の ClickHouse スキャンはなく、スキャンと同じ数値になります（`pipeline/reports/overview.py` 冒頭のモジュールの docstring）。時間帯の分布（`peak_hour`）は、範囲にわたる `_peak_hour_by_dow()` から来ます。日ごとの `agg_hour_daily` を、曜日とサービスの絞り込みの日付で絞って使い、ライブのスキャンは `routes` の絞り込みがあるときだけです（そのテーブルは全系統をまとめているため）。`routes` の絞り込みでは、このスキャンがリクエストで唯一の ClickHouse の処理なので、失敗してもそのフィールドだけが null に縮退します。粒度をライブの ClickHouse スキャンで取るのは、`agg_hour_daily` では分けられない、端が 1 時間の途中にある帯（`_band_aggregate_answers`。そのような帯はありません）と、analyze がまだ `agg_route_band_daily` を作っていない事業者（`_band_aggregate_built`、`agg_table_state` から読みます。空の行が、出発のない帯のように読めてしまうため）だけです。そのスキャンが ClickHouse クライアントの行数上限や時間の予算を超えたときは、範囲の系統だけで取り直し、範囲より前の日が必要なフィールド（基準とその差、`movers`）と時間帯の分布は null に縮退します。`headline.reference` は Postgres だけを読みます（`_reference`）。見出し自身の `_headline_stats` を通した `agg_daily_trend`、または時間帯指定のときは `agg_hour_daily`（時間を 24 で割った余りを、帯の 1 時間単位の端と照合します）に加え、事業者の収集日の数の 1 回のカウントを使います。`updates` はスキャンしないので、粒度が縮退しても基準は残ります。 |
| `useReport(agencyId, "route_table", …)`（`RoutesPreview`） | `GET /api/{agency_id}/reports/route_table?sort=avg&limit=5` | 見出しの窓での路線テーブルそのもののレポートです（`analysis-tab.md` ▸ The Routes table）。窓が要約から来るので、要約が返ってから 1 度だけリクエストします。時間帯指定、またはヒストグラムの両端のバケットにかかる定時の許容幅のときは、ライブの ClickHouse スキャン（`compute_route_table`）で、その結果のキャッシュを、同じスコープの路線テーブルが再利用します。要約の `top_delayed.route_count` は、同じ窓でこのレポートが除外するものを除外する（`_top_delayed`）ので、見出しの「N / M 系統」とプレビューの「M 系統が対象です」は同じ母集団です。 |

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/OverviewTab.tsx` | 概況タブのシェル: モーダルの開閉状態、空の状態の判定、路線・時間・日種別・事業者の比較へのスコープ付きリンク |
| `frontend/src/components/OverviewHeroRow.tsx` | 見出しの数値とその定義・根拠、比較の行、推移カード、ファクトカード |
| `frontend/src/components/overview/HeadlineReference.tsx` | 見出しの過去 90 日の基準の行、判定のチップとヒント |
| `frontend/src/components/overview/RoutesPreview.tsx` | 「路線」画面の表の先頭 5 行と、その表へのリンク |
| `frontend/src/components/ConcentrationBar.tsx` | パレートバー（カード／モーダルの形）と movers の一覧 |
| `frontend/src/components/ServiceSplit.tsx` | 日種別の文、日種別ごとのバー、日種別・事業者の比較へのリンク |
| `frontend/src/components/OverviewModal.tsx` | 集中度カードが開くモーダルの枠 |
| `frontend/src/components/overview/RevealSection.tsx` | 集中度カードがスクロールで現れる動き。静止時の内容は常に見える |
| `frontend/src/components/scope/ScopeBar.tsx` | スコープバーとそのポップオーバー |
| `frontend/src/api/hooks.ts` | `useOverviewSummary`、`useReport` |
| `frontend/src/styles/overview.css` | 概況固有のレイアウトと余白 |

**バックエンド**

| ファイル | 役割 |
|---|---|
| `api/routers/overview.py` | `GET /overview/summary` |
| `pipeline/reports/overview.py` | `compute_overview_summary()` と、そのモジュールごとの補助関数（見出しとその基準、movers、集中度、遅れた系統の数、ピーク時間、サービス別の内訳）。速い経路とライブのスキャンの使い分けは、モジュールの docstring に記載 |
| `pipeline/analyze.py`, `pipeline/ch_aggregates.py` | この画面が読む `agg_daily_trend` と `agg_hour_daily` を作ります。`ch_aggregates` が ClickHouse で計算し、`analyze` が Postgres へコピーします |
| `pipeline/day_types.py` | 事業者の `static_calendar` / `static_calendar_dates`（`pipeline/static_loader.py` が読み込み）から各サービス日を日種別に分類し、平日の規則を代替とします |

## 手動での確認方法

**自動テスト:**

- フロントエンド: `frontend/src/tabs/OverviewTab.test.tsx`、
  `frontend/src/components/OverviewHeroRow.test.tsx`、
  `frontend/src/components/overview/HeadlineReference.test.tsx`、
  `frontend/src/components/overview/storySentence.test.ts`、
  `frontend/src/components/ServiceSplit.test.tsx`。
- バックエンド: `tests/api/test_overview.py`（`/overview/summary`）、
  `tests/api/test_overview_reference.py`（基準の窓、見出しとの一致、見送りの理由）、
  `tests/unit/test_day_types.py`（日種別の解決）。

**手動のクリックスルー**（`make serve` と `make frontend-dev`、または単一オリジンなら `make serve` のみ）:

1. `make bootstrap && make serve`（ホットリロードには `make frontend-dev` を併用し、`:5173` で開きます）。`make bootstrap` だけでは DB は空のままなので、先にデータを読み込みます。`make fetch-ingest`（または `ingest_live` の前に `make load_static`）を実行し、その事業者について `make analyze` を実行します。
2. アプリを開きます。初回または記憶済みの事業者選択と、`/agencies/{id}` だけの URL は、どちらも概況（`/agencies/{id}/pulse`）に着きます。ほかの画面からは、レールの「概況」をクリックします。
3. データがあれば 3 段が表示されます。数値カード（数値、1 行の比較、定義と根拠を述べる文。期間はスコープバーだけに名前が出ます）が「日ごとの平均遅延」カードの横にあり、その下にファクトカード、日種別のバー、集中度バーが最初から見えていて、その下に「確認が必要な系統」のプレビューが続きます。データがまだなければ、代わりに空の状態が表示されます。
4. 集中度バーのカードをクリックします。`OverviewModal` が大きい形で開きます。
5. 「…系統をすべて見る →」、最も遅れる時間帯のカード、「推移を「時間」で見る →」、日種別カードのリンクをたどります。どの遷移先も同じ期間と絞り込みを示し、路線テーブルはプレビューの系統と数値を先頭に開きます。遅れた系統のカードだけは例外で、同じ画面の「確認が必要な系統」のプレビューまでスクロールします。
6. スコープバーの期間・曜日・時間・系統を変えます。すべてのモジュールが `useOverviewSummary` で再取得されます。

## i18n

- フロントエンドの文字列は `frontend/src/i18n/locales/{ja,en}.json` の `overview.*` 名前空間にあります（キーの対応は `npm run lint:i18n` で CI が検査します）。レールの項目の `nav.pulse` と、スコープバーが使う共通の `scope.*` 名前空間も使います。
- この画面にはサーバー側の `_LOCALES` 文字列がありません。`overview_summary` はロケールを受け取りません。ペイロードにはサーバーで文言化されるものがなく（`api/routers/overview.py` の docstring）、数値と文字列のデータを、フロントエンドが自前の `t()` 呼び出しですべて描画するためです。
