# 路線分析タブ

[English](route-analysis-tab.md) | 日本語

系統ごとのページです。選んだ1つの系統だけを対象にした、区間ごとの分析の作業場です。停留所ごとの平均遅延の横棒、小さな地図、前の期間との比較（任意）、系統のダイヤ適合、条件を反映した CSV の書き出しがあります。読み手は、一覧から系統を選び、その系統のどこで遅れが積み重なるのかを知りたい人です。

## 画面への行き方

- 経路：路線のページ（`/agencies/:agencyId/routes/:routeCode`）です。`frontend/src/tabs/RouteDossier.tsx`（`React.lazy` で読み込みます）が表示し、その中で `RouteAnalysisTab` を描画します。パスの系統は `ScopeRouteContext`（`frontend/src/api/scope.ts`）を通して画面に届きます。`routes` パラメーターがなければ、ページ内の `useScope()` はその系統に絞った条件を返します。そのため、ページを開いても系統の絞り込みは書き込まれず、レール、コマンドパレット、ほかの画面がそれを引き継ぐことはありません。`routes` パラメーターは系統の選択操作による要求です。別の系統が1つなら、ページはその系統のパスへ移ります（画面は表示されたままなので、サブタブと地図は残ります）。複数なら、選択は路線の一覧（`/agencies/:agencyId/routes`）に渡されます。
- `/agencies/:agencyId/route-analysis` と `/agencies/:agencyId/analysis/where` は、`routes` がちょうど1系統を指すとき、`routes/<route_code>` へリダイレクトします。このとき `routes` は外し、残りのクエリ（`sub_tab`、`compare`、絞り込み条件）は引き継ぎます。それ以外の選択は路線の一覧へ移ります。ページの見え方は1つで、パネルは `sub_tab` だけで決まります。
- レールの「路線」（`nav.routes`）から入り、一覧の順位表の系統名（`frontend/src/components/ReportTable.tsx` の `RouteCell`。現在の条件を引き継ぎます）を開くか、系統を直接開くほかのリンクから来ます。リンクはすべて `frontend/src/routes/destinations.ts` の `routeHref`/`routesHref` が作ります。コマンドパレットの系統の行（系統名ごとに1行で、路線の画面が最後に示した条件で開きます。1系統の行はそのページを、複数系統の行はそれらに絞った一覧を開きます）、ライブの便のパネル（`routes/<route_code>`）、レールのピン留めした系統、レポートの確認が必要な系統の行と保存した分析がそれにあたります。
- 最上位のコンポーネント：`frontend/src/tabs/RouteAnalysisTab.tsx` です。前の期間と比べる切り替え（`?compare=1` 検索パラメーター）、表示中の経路（`?variant=<shape_id>`）、選択した停留所、4つのサブタブ（`stops`、`marey`、`map`、`timetableFit`）のどれが開いているか、ダイヤ図でなぞる時刻を持ちます。

画面の見え方と操作は次のとおりです。

- **条件バー**：共通の `ScopeBar`（`frontend/src/components/scope/ScopeBar.tsx`。`analysis-tab.md` の「The scope bar」の節を参照）です。保存したビューが付きます。「保存したビュー ▾」はこのページの条件を系統ごと保存し、そのポップオーバーは系統を指定しない保存したビューをこのページの系統として示し、最後には「マイ系統にピン留め」（`PresetMenu` が `pageRoute` を受け取ると出る `PinRouteButton`）があって、このページの系統をレールの「マイ系統」にピン留めします。系統の項目はこのページの系統を示し、変更の印は付かず、リセットでも消えません。ここで系統を1つ選ぶとページがその系統へ移り、複数選ぶと路線の一覧へ渡します（`RouteDossier`）。期間、曜日、時刻表、時間帯、定時の許容幅は、ほかの画面と同じように効きます。条件が使われないのは、停留所ごとの遅延（`route-shape`）、サマリーの定時率の一覧（`components/analysis/agencyOnTime.ts` の `useAgencyOnTime`）、運行の目標のどれも使わなかったときだけです。ほかの画面から引き継いだ停留所や方向は適用されず、既定値と違う場合は灰色で示します。時刻は時間帯に譲ります。このページは1日を時間帯で区切るためで、時間の項目は「リセット」で消すまで使われないと示します。失敗した節は何も使わなかったものとして数え、節の再読み込み中は最後に完全だった答えを表示します。ページの中では、条件は常にパスの1系統を保持します（上の `ScopeRouteContext` を参照）。系統がページそのものであって絞り込みではないため、空の状態に「系統の絞り込みを外す」という回復の操作は出ません。`RouteAnalysisTab` 自体は、`ctx.routes.length !== 1` のときはデータを描かず、系統を1つ選ぶよう促す `EmptyState` を表示します。
- **サマリー**：`frontend/src/components/analysis/RouteSummaryStrip.tsx` です。1枚のカードで、最初の1文がその系統の事業者（名前は `useAgencies` から）の中での位置を述べます。平均遅延と順位のある系統の中での順位、定時率と低い順での順位、5分を超えて遅れた出発の割合です。続いて5つの数値を並べます。平均遅延と順位、定時率（定時の定義つき）、5分超の割合とその出発の数、遅れの中央値と1割の出発が達する遅れ、観測数と期間の日付です。どれも事業者全体の `ranking`、`on_time`、`worst_5min` のレポート（一覧すべてを読むので、除外のルールと順位の下限は路線の一覧と同じです）から読み、平均遅延の順位は、一覧が遅れの大きい順に並びそれより上の系統をすべて含むので、その系統が順位の一覧にあれば示します。定時率の順位は、順位の一覧と定時率の一覧をどちらもすべて読めたときだけ示します。リンクは、その系統を時間（`trend`）と要因（`dwell_run`）のページで開きます。
  - 平均遅延、定時率、5分超の割合の下に、その系統自身の直近90日を `on_time` レポートの `reference` から示します（`frontend/src/components/analysis/RouteReference.tsx` の `RouteReferenceNote`。算出と示さない場合は [analysis-tab.ja.md](analysis-tab.ja.md)の「路線の表」▸「過去の基準」のとおりです）。基準の数値と、中立的なチップ「過去90日より改善」「過去90日とほぼ同じ」「過去90日より悪化」を並べます。平均遅延は概況が見出しの数値を判定するのと同じ規則で判定し（`avgDelayReferenceJudgement`：0.1分未満、または5%未満の差は「ほぼ同じ」）、定時率は路線の表と同じ規則で判定し（`onTimeReferenceJudgement`：1ポイント未満）、5分超の割合は同じ許容幅で判定します（`late5ReferenceJudgement`）。基準を示せないときは、その理由を定時率の下に一度だけ示します。そこには規則を説明する ⓘ もあります。
- **各停留所が拠る観測の数**：見出しの下の1文で、どのサブタブでも、停留所ごとの平均が拠る観測数の範囲を示します（`StopSamplesNote`）。最も観測の多い停留所でも少数データの下限（`FEW_DATA_MIN_SAMPLES`、100）に届かないときは、1つの停留所だけでは読めないと述べ、一部だけが届かないときはその下限を示します。
- **経路の選択**：`frontend/src/components/analysis/RouteVariantPicker.tsx` です。その系統で観測した経路（GTFS の shape）を、系統全体の観測に占める割合とともに示します。「逆方向」のボタンは、同じ両端の停留所を逆向きにつなぐ経路のうち、最も観測の多いものを選びます。方向を見分けるのは `direction_id` ではなく経路です。`direction_id` は任意で空のことが多く、フィードによっては方向ごとに別の系統コードで運行するためです。経路が1つの系統では表示しません。
- **遅れが増える区間**：`segments` の増加が大きい上位2つを、サブタブの上の1文で示します。
- **ヘッダーの操作**：書き出しのメニューだけです。メニューの「CSV（.csv）」は、読み込み中、エラー時、要求した比較をまだ取得中か失敗したときは灰色になります（`aria-disabled`。保持期間の下限より前から始まるために拒まれた比較は、これを妨げません）。保存とピン留めはここではなく、条件バーの「保存したビュー ▾」で行います。メニューに印刷の項目はありません（`showPrint={false}`）。管理者には「スナップショットを作成」も出て、路線のページの数値を固定します（`screen: "route_page"`）。ヘッダーの上のパンくずは路線の一覧へ戻るリンクで、ページの下の1行にはその系統の `route_id` を示します。一覧には出ない値です。
- **比較のチェックボックス**（「前の期間と比較」）：オンにすると、`ctx.from` の前日で終わる同じ長さの期間（`components/analysis/routeDossier.ts` の `previousWindow`）について、同じ系統の停留所ごとの値を、表示中の経路で取得し、各停留所のその平均を横棒の脇の列に加えます。停留所の ID と順序で対応づけるので、どちらかの期間にない停留所は補間せず、「—」と示します。
- **4つのサブタブ**：「停留所順」（`stops`。既定のタブです。`frontend/src/components/analysis/RouteStopDelay.tsx` の `StopDelayBars`。系統の順に1停留所1行で、すべての停留所に名前を付けて並べます。順番、0から始まり10分か最大の平均を超える次の切りのよい値で終わる目盛りの上の、平均遅延の1色の横棒、5分の線、小数1桁の平均、比較がオンのときは前の期間の平均、観測数です。観測のない停留所も行を残し、横棒の位置にその理由を示します。平均が負なら横棒は描かず、符号つきの値を残します。停留所の名前で、その停留所を選べます）、「ダイヤ図」（`marey`。`frontend/src/components/charts/MareyDiagram.tsx`。時間と距離の図で、その系統が最後に観測された日の各便を、縦に停留所の順序、横に時刻をとった1本の折れ線で描きます。比較がオンのとき、1週間前の同じ日を参考として薄く背後に描きます。2つ目の測定値ではありません。1分刻みの時刻のスライダーは、その時刻に運行中の便を明るいまま残し、ほかを目立たなくし、それぞれの位置を停留所のリボン上に示します。時刻が3つ以上ある便で、すべての停留所の予定時刻が同じ値なら、フィードがその便の出発時刻しか伝えていないということなので、描画、スライダー、地図上の位置から除き（`mareyLayout.ts` の `plottableTrips`）、除いた数を注記します。その日の便に停留所ごとの時刻がまったくないときは、1週間前の線が描けるとしても、注記が図の代わりに出て、各便の出発時刻と終点の遅延の表を示します。リボンと遅れが最大の時間帯は、運行したすべての便を数えます。出発時刻と停留所ごとの遅延は、そのようなフィードも伝えているからです。2つの停留所が同じ時刻のものは描いたままにします。短い区間の予定は、両方に同じ時刻を置くことがあるためです）、「地図」（`map`。`frontend/src/components/analysis/AnalysisMap.tsx`。初めて開いたときにだけ読み込み、その後は破棄せず隠します。なぞる時刻を決めているときは、同じ便の位置を停留所の間で補間し、遅延で色分けして描きます）、「ダイヤ適合」（`timetableFit`。`frontend/src/components/analysis/TimetableFit.tsx`。系統の区間ごとの観測した走行時間を、1つの時間帯について時刻表の値と並べ、系統の順に示します。順位は付けません。定義は[算出方法](../methodology.md#主な指標)にあり、このタブ自身の注意書きがあります）。ダイヤ図のタブは、共通の期間の絞り込みにかかわらず、その系統が最後に観測された日を読みます。絞り込みの終了日は、その系統が走らなかった日であることがよくあり、何もない図からは何も分からないためです。このページにもうないサブタブ（`trend`、`byStop`）を指すアドレスは「停留所順」を開きます。
- **選択した停留所の欄**：すべての停留所の `<select>` と、選択中の停留所の平均遅延と観測数、その停留所の地点の画面へのリンクです。
- 注意書きの1行（ダイヤ適合以外のすべてのサブタブ）は、横棒が停留所ごとの平均であること、区間の増加は両方の停留所で同じ便を対にしていること、始発からの区間は除いていること、これだけでは原因は分からないことを述べます。
- サブタブの上の2つのパネルは別の機能のものです。運行の目標（`PerformanceStandardPanel`。[analysis-tab.ja.md](analysis-tab.ja.md)の「目標」を参照）と、管理者にだけ、その系統の成績表（[route-report-card.ja.md](route-report-card.ja.md)）です。

## リクエストの経路

| フロントエンドのフック | エンドポイント | データの出どころ |
|---|---|---|
| `useRouteShape(agencyId, route, ctx, shape)`（現在の期間。同じ `shape_id` で前の期間を取る2回目の呼び出しは、比較のチェックボックスがオンのときだけ発行します） | `GET /api/{agency_id}/route-shape?route=...&shape=...`（`api/routers/map.py: route_shape`） | `pipeline/reports/map.py: compute_route_shape()`。Postgres の `agg_route_daily` で存在を確かめる軽い事前チェックのあと、ClickHouse の `updates` を重複排除してその場で走査し、その系統で最も多い `shape_id` を投票で決め（要求された `shape_id` がその系統のものなら、それに固定します）、停留所ごとの平均出発遅延を求めます。形状と停留所名は Postgres の `static_stops`/`static_shapes` と結合します。`variants`（観測した各 shape の両端の停留所と割合）と `segments`（連続する停留所の組ごとの、両方で観測した便・日についての平均増加。始発からの区間は除きます）も返します。このエンドポイントには事前集計の高速な経路がなく、リクエストのたびに ClickHouse をその場で走査します。 |
| `useReport(agencyId, "ranking" \| "on_time" \| "worst_5min", agencyCtx, WHOLE_LIST)`、`useAgencies()` | `GET /api/{agency_id}/reports/{type}`、`GET /api/agencies` | サマリーの数値と、その1文の事業者名です。条件の `routes` を空にして、各一覧がすべての系統を順位づけるようにします。`on_time` のレスポンスの `reference` にその系統の直近90日が入っているので、基準のために別のリクエストは要りません。 |
| `useRouteTrips(agencyId, route, { timeBand })`（当日。1週間前の同じ日を取る2回目の呼び出しは、比較がオンで、当日の日付が分かってからだけ発行します） | `GET /api/{agency_id}/today/route/{route}/trips`（`api/routers/map.py: route_trips`） | 1つの系統の1サービス日の、便ごと・停留所ごとの遅延で、ダイヤ図の折れ線のもとになります。読み取り専用の ClickHouse の重複排除クエリで、件数は `MAX_ROUTE_TRIPS` までです。日付は、共通の絞り込みの期間とは関係なく、その系統が最後に観測された日が既定です。 |
| `useTimetableFit(agencyId, ctx, route)`（`components/analysis/timetableFitApi.ts`） | `GET /api/{agency_id}/segments/timetable-fit?route=...`（`api/routers/segments.py`） | ダイヤ適合タブの、時刻表の区間ごと・時間帯ごとの走行時間と、算出方法の `definition` です。 |

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/RouteDossier.tsx` | 系統のページのルート。パスの系統を `ScopeRouteContext` で渡し、別の1系統の選択に従い、複数なら路線の一覧へ渡します |
| `frontend/src/tabs/RouteAnalysisTab.tsx` | タブの外枠。比較の切り替え、停留所の選択、サブタブの状態、なぞる時刻 |
| `frontend/src/components/analysis/RouteStopDelay.tsx` | タブの外枠が組み合わせる、停留所の横棒、観測数の1文、選択した停留所の部品（`StopDelayBars`、`StopSamplesNote`、`SelectedStopAside`、`RiseHeadline`） |
| `frontend/src/components/analysis/TimetableFit.tsx` | ダイヤ適合のサブタブ |
| `frontend/src/components/charts/MareyDiagram.tsx` | 1日の便の時間と距離の図。任意で1週間前の便を背後に描きます |
| `frontend/src/components/charts/mareyLayout.ts` | ダイヤ図の軸、時間の範囲、便の折れ線を決める、副作用のないレイアウトと幾何の計算 |
| `frontend/src/components/charts/StopRibbon.tsx` | ダイヤ図の脇の停留所の軸のラベルと、なぞった便の位置の印 |
| `frontend/src/components/charts/mareyScrub.ts` | 副作用のないなぞりの計算。ある時刻に運行中の便と、それぞれの停留所の軸上・地図上の位置 |
| `frontend/src/styles/scrubber.css` | ダイヤ図のスライダーとライブの1日再生のレールが共有するスライダーの見た目 |
| `frontend/src/components/analysis/AnalysisMap.tsx` | 選んだ系統の停留所と、なぞった便の位置を示す小さな地図 |
| `frontend/src/components/analysis/stopSeries.ts` | `orderedStops()` / `matchedPrevious()`：停留所の並べ替えと、前の期間との対応づけ。`stopBarScale()` / `barShare()` / `stopSamplesRange()`：横棒の目盛りと観測数の範囲 |
| `frontend/src/components/PresetMenu.tsx` | 条件バーの「保存したビュー ▾」。このページでは最後に「マイ系統」へのピン留めが付きます |
| `frontend/src/components/analysis/csv.ts` | すべての分析・レポート画面が共有する `downloadCsv()` |
| `frontend/src/api/hooks.ts` | `useRouteShape`、`useRouteTrips` |
| `frontend/src/routes/destinations.ts` | `routeHref` / `routesHref`。このページと一覧へのリンク |

**バックエンド**

| ファイル | 役割 |
|---|---|
| `api/routers/map.py` | `GET /route-shape`、`GET /today/route/{route_code}/trips` |
| `pipeline/reports/map.py` | `compute_route_shape()`、`route_exists()` |

## 手動での確認方法

**自動テスト：**

- フロントエンド：`frontend/src/components/analysis/workflows.test.tsx`（`RouteAnalysisTab` と `ReportsHomeTab` を実際のルートでまとめて描画します）、`frontend/src/tabs/RouteDossier.test.tsx`（`routes` パラメーターなしのパスの系統、再マウントなしで選んだ系統へ移ること、路線の一覧への引き渡し）、`frontend/src/tabs/RoutesIndex.test.tsx`（一覧が持つ順位のレポート。系統を選ぶ専用の部品はありません）、`frontend/src/routes/legacyRedirects.test.tsx`（`route-analysis` と `analysis/where` のリダイレクト）、`frontend/src/components/analysis/StopDelayBars.test.tsx`、`frontend/src/components/analysis/stopSeries.test.ts`、`frontend/src/components/charts/MareyDiagram.test.tsx`、`frontend/src/components/charts/mareyLayout.test.ts`、`frontend/src/components/charts/mareyScrub.test.ts`、`frontend/src/components/analysis/TimetableFit.test.tsx`、`frontend/src/styles/focusedAnalysis.css.test.ts`。
- バックエンド：`tests/api/test_api_map.py`（`api/routers/map.py` にある地図タブのほかのエンドポイントとあわせて `/route-shape` を確かめます）、`tests/clickhouse/test_range_updates_filter_ch.py`（`compute_route_shape()` が `updates_filter_ch` 経由で走査する `build_updates_filter_ch` のフィルター）、`tests/unit/test_response_schema_ratchet.py`（レスポンスモデルがまだないエンドポイントに `/route-shape` を挙げます）。

**手動での確認**（`make serve` と `make frontend-dev`）：

1. `make bootstrap && make serve`（と `make frontend-dev`）を実行します。先にデータを読み込んで分析します。`make fetch-ingest`（または `ingest_live` の前に `make load_static`）を実行し、続けてその事業者に `make analyze` を実行します。
2. レールの「路線」をクリックすると URL が `/agencies/:agencyId/routes` になります。順位表の系統名をクリックすると URL が `/agencies/:agencyId/routes/<route_code>` になります。
3. 停留所の横棒、ダイヤ図、地図、ダイヤ適合が表示されることを確かめ、4つのサブタブを切り替えます。条件バーの系統の項目で別の系統を1つ選んで「適用」を押すと、パスがその系統へ移ります。複数選ぶと路線の一覧に移ります。
4. 「前の期間と比較」を切り替えます。停留所の横棒の脇に、選んだ期間の前の同じ長さの期間の列が出て、ダイヤ図の背後に1週間前の便が出ます。前の期間にデータがなければ「比較期間のデータはありません」と表示されます。
5. 横棒の停留所の名前か、欄のドロップダウンで停留所を選びます。選択が、横棒と欄の遅延・観測数の表示で同期します。
6. 条件バーの「保存したビュー ▾」を開くと、最後に「マイ系統にピン留め」があります。押すと、その系統がレールの「マイ系統」に並びます。名前を付けてビューを保存すると、メニューに並び、開くと同じ条件でこの系統に戻ります。
7. 「書き出し」を開き、「ダウンロード」の下の「CSV（.csv）」を選びます。停留所ごとの行のファイルができ、比較がオンのときは比較期間のフッターが付きます。

## 多言語対応（i18n）

- この画面自身の文言は、既定の `translation` 名前空間の `frontend/src/i18n/locales/{ja,en}.json` ではなく、`design` 名前空間（`frontend/src/i18n/design.ts`。`useTranslation("design")` で読み込みます）にあります。この画面が載せる共有のコンポーネント（条件バー、基準の注記）は、前者のファイルを読みます。`design.ts` は `ja`/`en` のオブジェクトを TS モジュールの中に直接持ちます。`npm run lint:i18n` のキーの対応の確認は2つの `locales/*.json` だけを読みます。`design.ts` の `ja`/`en` のキーの対応は、`frontend/src/i18n/design.test.ts` が確かめ、これを `npm run test` と CI の `npm run test:coverage` が実行します。`npm run lint:i18n` の用語集の確認は `design.ts` の表記の揺れを調べ、`npm run lint:i18n-strings` は `src/i18n/design.ts` を名前で除外します。
