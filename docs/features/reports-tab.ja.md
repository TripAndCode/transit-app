# レポートタブ

[English](reports-tab.md) | 日本語

印刷できる期間のまとめです。期間の平均遅延を3つの数字と根拠とともに示し、その横に、スパイクの日を挙げた日別の平均遅延のグラフを置きます。ほかに、共通のフィルタ期間で最も遅い10系統、見出しの横の書き出しメニュー1つ（グラフのPNG、まとめたCSV、共有リンク、ブラウザの印刷/PDF）、ブラウザ内に保存する分析のブックマークを備え、さらに詳しいレポートへ進む「時間」へのリンクがあります。

最も遅い系統の表が系統ごとの観測数を表示するのは、読者の統計表示の設定がオンのときだけです（`analysis-tab.md` ▸ The Routes table）。まとめたCSVには常に含まれます。

## 利用者がここへ着くまで

- URL: レポートは `/agencies/:agencyId/reports` で、`frontend/src/tabs/SavedExportTab.tsx`（`React.lazy` で読み込み）が描画します。`doc` 検索パラメータが4つのビューのどれかを選び、画面上部のストリップがそれぞれへリンクします。
  - `doc` なし: 印刷できる期間のまとめ（既定）。
  - `doc=saved`: 保存した分析。
  - `doc=council` または `doc=certificate`: 書き出し文書。書き出しの種類（`council_summary`、`delay_certificate`）を指す `report` パラメータもこのビューを開きます。
  - `doc=revisions`: 時刻表の改正を停留所ごとに比べるビュー（`RevisionsView`）。[annotations.ja.md](annotations.ja.md)で説明しています。

  このURLに残った `view` パラメータは、対応する `doc` に置き換えられます。`/agencies/:agencyId/saved` も同じようにここへリダイレクトされます（`frontend/src/routes/destinations.ts` の `savedTarget`）。`view=saved` は `doc=saved` に、`view=reports` は `doc=council` に、`report=<書き出しの種類>` はその種類の `doc` になります。`/agencies/:agencyId/reports/:reportType` は、その種類を載せる画面（`docs/features/analysis-tab.md` を参照）へ移ります。2つの書き出しの種類だけは、`doc=council` / `doc=certificate` を付けてここへ移ります。
- レールのナビリンク: 「レポート」の項目で、`frontend/src/components/sidebarNavItems.ts` の `SIDEBAR_NAV_ITEMS` の最後にあります（`nav.reports`: "Reports" / 「レポート」）。スマートフォンでは「その他」シートに入ります。
- ストリップのラベルは 期間のまとめ / "Period summary"、保存した分析 / "Saved analyses"、協議会向け報告・遅延の記録 / "Council report & delay record"、時刻表の改正 / "Timetable revisions" です（`saved.view_*`）。
- 期間のまとめと `doc=saved` のビューは `frontend/src/tabs/ReportsHomeTab.tsx` を描画し、同じ `doc` パラメータを読みます。書き出し文書は2つの書き出しの種類を指定した `AnalysisTab` を描画し、`doc=certificate` では `delay_certificate` を、それ以外では `council_summary` を開きます。
- どのビューでも見出しは レポート / "Reports" の1つで、その下の1行（`saved.subtitle`）も変わりません。文書を切り替えても、画面が何のためにあるかの言い方は変わりません。見出しの横に操作を置くのは期間のまとめだけで、その書き出しメニューを `ReportsHomeTab` が `ReportsActionsSlotContext`（`frontend/src/components/reportsActionsSlot.ts`）を通じてヘッダーに描画します。
- 利用者には `delay_certificate` が 「遅延の記録（参考）」 / "Delay record (for reference)" として見えます。事業者が発行する書類ではなく、事業者のリアルタイム配信から作る本サービスの参考資料なので、文面・CSVのファイル名・脚注は旧名（certificate）で呼ばず、印刷カードには事業者名を挙げた免責が付きます。種類のID、`doc=certificate` パラメータ、APIは旧名のままで、リンクや保存したビューが動き続けます。`tests/frontend/i18n_glossary.test.mjs` が、文面をこの名前に揃えています。
- 遅延の記録は4つの番号付きステップです（`frontend/src/components/analysis/DelayCertificateLookup.tsx`）。日（事業者の最終データ日までで、それより後の日を入力すると最終データ日に引き戻されます）、系統、便、そして乗客が乗った停留所の順です。始発を定刻に出た便でも、後の停留所には遅れて出ることがあります。そのため記録は、選んだ停留所での発車遅れを示し、便をその停留所の予定発車時刻で呼びます。文中の数字が合うようにするためです。「17:42発の便は、紙屋町東を8分遅れて発車しました（17:50）。」のようになり、定刻の発車や早発には 定刻に / 早く を使います。便の始発と行き先は、記録の「便」の行です。最後の2ステップは2つのエンドポイントが担います（`pipeline/reports/delay_record.py`）。
  - `GET /api/{agency_id}/delay_record/trips?date=&route=` は、その日に発車の読み取りがある系統の全便を、遅れの有無にかかわらず発車順に並べます。各行は 「17:42発 広島駅行き（旧道・八丁堀経由）」 の形で、始発時刻、プラットフォームの注記を除いた終点（`normalize_stop_name`）、その横にフィードの `trip_headsign` が入ります。フィードは行先表示に、行先と同じくらいの頻度で経由地・路線名・路線コードを入れるため、行先表示が終点の代わりになることはなく、終点の繰り返しにすぎないときは省かれます。一覧は時刻表ではなくその日の観測から作ります。読み込んだ時刻表だけが残るため、時刻表の開始前の日には計画がありませんが、フィードはその日の便を記録していました。読み取りのない便には記録がなく、一覧に出ません（「一覧にない便は、この日のリアルタイムデータに記録がありません。」）。
  - `GET /api/{agency_id}/delay_record/stops?date=&route=&trip=` は、便の停留所を順に、予定時刻と発車の読み取り（なければなし）とともに並べます。ステップ4は記録のあるものに 「（記録あり）」 を付け、読み取りのない最終停留所は省きます。フィードが最終停留所では到着しか報告しないためです。

  どちらも1事業者・1運行日・1系統（と1便）を、共通の重複排除（`build_dedup_ch_sql`: 遅延のクランプ内で、停留所イベントごとの最新のもっともらしいポーリング）を通してClickHouseから読みます。フィルタはすべて行レベルの述語なので、ClickHouseは集計の前にPREWHEREで適用します。`updates` は `captured_at` を `route_code` と `trip_id` の前にして並べているため、日付が読むグラニュールを絞り、系統と便のフィルタがその中の行を絞ります。停留所の予定時刻は、読み取りと一緒に静的結合が保存した `scheduled_sec`（遅延を測った時刻表）で、実際の時刻はそれに遅延を足したものです。`scheduled_sec` がなければ、時刻表のその停留所の発車時刻になります。どちらも同じ方法で運行日の中に置かれる（`service_day_offset` / `clock_to_sec`）ので、フィードの延長されていない 「00:10」 は夜の後に位置し、時刻表の 「24:15」 と並びます。読み取りの `scheduled_time` の時計は使いません。aomori_regex の取り込みは、全停留所に便の開始時刻（trip_id から取ったもの）を書くためです。24:00を過ぎる時刻は翌日として読みます（「翌00:12」）。

  停留所名、便の始発、行き先は、読み込んだ時刻表がその記録の日にその便を走らせるときだけ、時刻表から取ります（`pipeline.planned_trips.running_trip_join`、計画便数が数える運行ルールです）。そうでないときステップ3は、便を始発ではなく最も早い記録時刻 「最初の記録 18:04（時刻表と照合できず）」 で呼び、停留所は予定時刻とともに 「停留所（時刻表と照合できず）」 と読み、記録は便を照合できなかったと述べます。発車の読み取りがない停留所を選んだ場合は値を出さず、リアルタイムデータにないことを述べて、前後の最寄りの記録のある停留所を遅れとともに示します。trip_id は便が走る日ごとに繰り返されるため、各選択はそれを選んだ日と系統を保ちます。レスポンスにサーバー側の文面はなく、記録の文はSPAのもの（`reports.certificate.*`）です。
- 職員は、検索の下の 「遅れた便の一覧（各便の最初に記録された停留所での遅れ）」 を開けます。検索が示す日の全系統の遅れた発車（レポートの既定のしきい値）を、その日のCSVとともに、開いたときにだけ取得して並べます。これは `delay_certificate` で、便ごとに最も早く記録された停留所の1行を保ち（`argMin(…, stop_sequence)`）、一覧の見出しと注記がそれを述べます。フィードは便の最初の停留所について何も送らないことが多いので、各行は、読み込んだ時刻表がその停留所を便の始発とするかも示します（`compute_delay_certificate` の `stop_name`/`stop_is_first`。上と同じく、読み込んだ時刻表がその日にその便を走らせるときだけ名前が付きます）。CSVは両方の列を残します。記録の日と系統が範囲のすべてなので、この文書にスコープバーはありません。
- 協議会文書の計画便数・実行便数・運行率が数えるのは、時刻表が計画する日だけです。時刻表を読み込んでいた間に `planned_trips_daily` に保存されたその日の件数か、なければ読み込み済みの時刻表のその日の計画を使います（`pipeline/planned_trips.py`）。そうした日が期間に満たないとき、計画便数のタイルはレスポンスの `covered_days`/`window_days` から 「※時刻表に計画がある16/30日分」 と述べます。事業者の一覧と同じ表現で、脚注も繰り返します。最初の保存より前の日は数えません。その時刻表を置き換えた再読み込みで、計画がすでに消えているためです。
- 協議会文書のタイルは 定時率、早発率（数え始めるしきい値、つまり定義の `early_departure_sec` を示します）、平均遅延、観測数（停留所単位）（便ごと停留所ごとに1観測なので、計画便数よりずっと大きくなります）、計画便数、運行率、他事業者との比較 です（`frontend/src/components/analysis/CouncilSummaryBlock.tsx`）。運行率が測れないときは 「—」 を表示し、レスポンスの `delivered_missing` の理由を、事業者一覧と同じ言葉（`network.delivered_missing.*`）で示します。サーバーの脚注（`format_council_summary_footnotes`）も同じ理由を述べます。期間とその終わりまでの90日に運休を伝えなかったフィードは、何も測っていない100%ではなく 「運行率：—（この配信は運休を伝えていません）」 と読みます。定時の定義の脚注は許容幅を言葉で述べ、プリセットは識別子ではなく読み手向けの名前で示します。既定では 「定時の定義（業界標準）：定刻から5分以内の遅れと、1分以内の早発」、`legacy_60s` では 「定時の定義（従来の基準）：定刻から1分以内の遅れ（早発も定時として数えます）」 です。CSVの前書きは、書き出しを比べられるよう識別子を残し、横に同じ名前を添えます（`プリセット=standard_m1_p5（業界標準）`）。期間はリクエストの書き方にかかわらずプリセット名で呼ばれるので、スコープの `early=any&late=60` は `legacy_60s` と読みます。次の脚注は早発率を定義します（「早発率：定刻より1分を超えて早く発車した割合」）。CSVは 運行実績率(%) の後ろに 早発率(%) を置き、前書きがしきい値を述べます（早発率=60秒を超える早発の割合）。各数字は1行に収め（`white-space: nowrap`）、スマートフォンで数字が途中で折れないようにしています。
- 協議会文書は、その事業者の数字が事業者一覧の比較可能性の条件を満たすかを述べます。条件の定義は [network-tab.ja.md の比較可能性の判定](network-tab.ja.md#比較可能性の判定)にあります。
  - `compute_council_summary` は、事業者の行を、同じ日付に対する一覧自身のキャッシュされた `compute_network_summary` から取ります。そのため協議会レポートと一覧は1つの結果を読み、analyze実行の直後で一覧のキャッシュが切れる前でも食い違いません。したがってカバレッジは、この事業者自身の最終日ではなく一覧の `coverage_through`（network-tab.md を参照）で止まります。古さの注記とデータ品質の割合も同じ行から来るため、品質の注記と `clamp_high` の判定は同じ割合を表示します。
  - キャッシュされた一覧にまだその事業者がない間（事業者APIを通さずに追加され、そのAPIが一覧を無効化しなかった場合）、または一覧を作れない間（どれかの事業者の数字の読み取りに失敗した場合）、`comparability` は null です。タイル、脚注、CSVの列は推測せずに省くか空にし、レポートは古さと品質の割合を自分の事業者から読みます。
  - 判定は一覧の数字を読みます。事業者全体、期間のすべての日、一覧の定時の定義、つまり既定のプリセット（`standard_m1_p5`）です。系統・日・サービス・時間帯のフィルタや別の許容幅は定時の数字を変えますが、判定は変えません。事業者全体の脚注は比較を事業者全体の数字に並べ、別の許容幅のもとでは、比較がすべての事業者に共通の定義を保つと脚注が述べます。
  - レスポンスは `comparability` として運びます。`comparable`、`reason`（一覧の `comparable_reason` コード）、`coverage_pct` とその `observed_trips`/`coverage_planned_trips`、`ci_low`/`ci_high`、`clamp_pct`、一覧の行の `planned_trips`/`delivered_missing`（カバレッジを測れなかった理由を述べるので、理由は判定と同じ読み取りから来ます）、そして条件の `thresholds` です。
  - タイル 他事業者との比較 / "Comparison with other operators" は 比較できます / "Comparable" か 比較できません / "Not comparable" と読みます。「比較できません」のときは、一覧の言葉で理由を示します（`frontend/src/components/comparabilityReason.ts` の `unrankedReason`、一覧と共通です）。
  - サーバーの脚注が同じ判定を述べます（`format_council_summary_footnotes`）。「※他事業者との比較: 比較の条件を満たします（観測カバー率 90.0%、定時率の95%信頼区間 87.8–91.8%）」。事業者がどれかの確認に失敗するときは 「…条件を満たしません。観測カバー率 41.0%（70%未満）。この事業者の数字を他事業者と順位付けて比べないでください。」 と読みます。理由は一覧の言葉と、一覧が表示する丸めを使います。数字がすべてフィードの予測遅延である間は、すべての確認を通る事業者でも 「…条件を満たしません。値はフィードの予測遅延（観測した通過時刻とのずれが事業者ごとに異なる）。…」 と読みます（`predicted_basis`）。
  - CSVは、定時率から運行実績率までの6つの定時・運行の列の後ろに、他事業者と比較できる（はい/いいえ）、比較できない理由（理由コード）、観測カバー率(%)、区間の下限/上限を追加します。日本語の脚注行は理由を言葉で書きます。
- 協議会文書は数字と文章の後に、その事業者が走る路線軸を名前で並べ、各事業者の計画便数、その事業者のシェア、各場所でのその事業者自身の数字を示します（[corridors.ja.md](corridors.ja.md#協議会向け報告)）。
- ライブ画面では、管理者に、期間が届く最新の発行済みの月について各系統の評価も見えます（[route-report-card.ja.md](route-report-card.ja.md#協議会レポートの系統ごとの評価)）。管理者だけのもので、印刷、スナップショット、ExcelとPowerPointのファイルには入りません。
- この文書は、名前が出るすべての場所（タブ、サブタイトル、レポートの行、印刷ヘッダー）で 協議会向け報告 / "Council report" と呼ばれます。
- 管理者が協議会レポートを印刷すると、その固定スナップショットを取り、スナップショットのリンクをフッターに印刷します（[snapshots.ja.md](snapshots.ja.md#紙に印刷する)）。
- 協議会レポートの書き出しメニューは、どの読者に対しても、Excelブックと3枚のPowerPointスライドとしてもダウンロードできます（[ExcelとPowerPoint](#excelとpowerpoint)）。
- 事業者ページの印刷物は、すべて背後のオープンデータのクレジットで終わります。期間のまとめ、協議会レポート、遅延の記録、ブラウザの印刷に送られるほかの画面すべてが対象です。クレジットは `PrintCredit`（`frontend/src/components/PrintFrame.tsx`）で、`App.tsx` の `<main>` の末尾に置かれ、印刷ヘッダーと同じく画面では非表示です。
  - 事業者の `feed_url` が公開されている出典のクレジットだけを載せます（`dataSourceOf`）。青森市営バスの場合は改変の注記付きのCC BYのクレジット、広島県バス協会の場合はCC0の謝意のクレジットです。
  - 紙にはリンクが残らないので、リンクした名前の後ろにそれぞれURLを付けます（`creditText`、`credits.link_with_url` のパターン）。そのURLは括弧に入るため、クレジットの文は、リンクした名前をほかの括弧の外に置きます。括弧の中にURLが入れ子になると、周りの文の一部に読めてしまうためです。両方のレンダラーのテストがこれを確かめます。
  - 協議会と遅延の記録のCSVは、同じクレジットを前書きの最後の行に付けます（`docs/features/analysis-tab.md` を参照）。
  - 期間のまとめのCSVは、見出し行から始まりクレジットは付きません。取り込む側が同じ形を読み続けられるようにするためです。
  - `frontend/src/components/dataSources.json` が唯一の出典リストです。ヘルプページ、ウェルカムのフッター、印刷のクレジット、フィードのホストのガードテスト、サーバーのCSV（`pipeline/data_sources.py`）がすべてこれを読みます。サーバーも同じ `credits.*` のロケールキーからクレジットの文を読み、両方のレンダラーは `tests/fixtures/data_source_credit_lines.json` に固定されています。

利用者が見るもの・できること:

- **まとめビュー**（既定）:
  - レポートの見出しの横の **書き出しメニュー**（`frontend/src/components/ExportMenu.tsx`）に、ページ単位の操作が入ります。推移グラフのPNG、まとめたCSV（推移と順位の行）、現在のURLをフィルタのクエリ文字列ごとコピーする 「共有リンクを作成」、そして 「印刷 / PDFで保存」（`window.print()`）です。
  - **スコープバー**（`frontend/src/components/scope/ScopeBar.tsx`）。ページの条件を設定し、述べる唯一の場所です。推移レポートの `scope_applied` が使わなかった条件は、既定と異なるとグレーで表示されます。
  - **期間のブロック**: 期間の数字を、それがまとめるグラフの横に1つの塊として置きます。
    - **平均遅延** が先頭で、ほかより大きく示します。概況の `headline.reference` と `ReferenceChip` で過去90日と比べ、基準が成り立つときに限ります。
    - その下に3つの数字、定時率、5分以上遅れた割合、観測数を置きます。平均遅延と観測数は概況サマリーの `headline`（全系統）で、2つの割合は路線の表のすべての系統（`route_table`、`reliable_min_samples` 回以上観測）を観測数で重み付けしてまとめたものです。事業者全体の割合を返すレスポンスがないためです。割合には、事業者全体の基準を持つレスポンスがないので比較を付けません。基準に届く系統がないときは、2つの割合が 「—」 を表示します。
    - 続いて根拠を述べる1文です。事業者と選んだ期間、観測した日数、割合がまとめる系統（またはまとめられない理由）を述べます。データのある日が期間に満たないときは、データのある最初と最後の日も挙げます。曜日や時刻表のフィルタのもとでは日数だけを述べます。フィルタ自体が日をまるごと除くのに、ページにはそれとデータの欠けを区別するカレンダーがないためです。
    - その横に **日ごとの平均遅延** の折れ線グラフ（`frontend/src/components/analysis/PeriodChart.tsx`）を置きます。その下の見出しが、平均が7日移動平均（`avg_min_smoothed`）を最も大きく上回った日を挙げます。グラフの読者が尋ねるスパイクです。続く短い一覧がその日の `top_offenders` を系統ごとの平均遅延とともに並べ、最後のリンク 「<日付>を「時間」で見る」 が、その日だけについて「時間」の `trend` レポート（`time?report=trend`）を開きます。平均を上回った日がなければ見出しも一覧もなく、1つのリンクが同じスコープのまま「時間」の `trend` レポートを開きます。
  - **確認する系統のセクション**: 最も遅い10系統を、路線の表自身の行として並べます（`route_table` に対する `ReportTable`、平均遅延順）。バー、ラベル、データ少数の印が路線の表と揃います。系統のセルはスコープのクエリ文字列を付けてその系統の個別ページ（`/agencies/:agencyId/routes/<route_code>`）へリンクし、行は1つの行として強調され、行ごとのボタンはありません。それ以上あるときは、何系統中いくつを表示しているかを1行で述べます。その下のリンクは、同じスコープで平均遅延順に並べた路線の表（`routes?sort=avg`）を開くので、先頭の行がこの一覧になります。
  - リンクとスイッチは印刷されません。印刷スタイルシート（`global.css` の `@media print`）は、統計のスイッチ、`.print-hide` のリンク、系統セルのシェブロンを隠し、リンクの色と下線を外してテキストは残します。グラフと一覧は印刷できる期間の文書の一部で、それぞれが自分の置き場を指します。
  - 書き出しメニューがページ唯一の書き出しです。そのCSVは、APIが返したすべての順位付き系統を含みます。
  - `DefinitionMetaBlock` は、ページで唯一の折りたたみの説明で（定時/遅れの許容幅、測定点、重複排除のルール、除外のしきい値）、推移レポートの `definition` フィールドから作ります。期間と系統は印刷ヘッダーとスコープバーにあります。
- **保存ビュー**（`?doc=saved`）: このブラウザに保存した、現在の事業者の分析を並べます（`frontend/src/components/analysis/savedAnalyses.ts`）。それぞれが保存したフィルタのクエリ付きで `routesHref` を通して開きます。保存した系統が1つならその系統の個別ページ、それ以外の選択なら路線の一覧です。この一覧は読み取りと削除だけで、新しく加わることはもうありません。この事業者の分析がないときは `EmptyState`（「このブラウザに保存した分析はありません」）が出ます。ローカル限りという注記の下の注記が、これら 「保存した分析」 を、スコープバーの 「保存したビュー ▾」 にある、ブラウザ内のビューである 「保存したビュー」 と区別し、これから条件を残すにはそちらを使うよう案内します。このタブは後者を並べません。名前はプライバシーポリシーのものです。ブックマークはブラウザ内のフィルタのスナップショットで、不変の過去の結果ではありません。開くと、そのフィルタのもとで今日のデータでAPIに問い合わせ直します。

## ExcelとPowerPoint

**凍結中です。** 書き出しの元になる協議会レポートとともに、どちらもコードに残って動き続けますが、新しいものは作りません。理由は[利用者と役割](audience.ja.md#凍結された機能)にあります。

サーバーは、協議会レポート自身のJSONレスポンス（スナップショットが固定する形）から両方のファイルを書くので、ライブのファイルとスナップショットのファイルは1つのコードパスから出ます。`GET /api/{agency_id}/reports/council_summary?format=xlsx` または `format=pptx` が、レポートの通常のクエリを受け取ります。ファイル全体は、`lang=en` で英語を求めない限り日本語で、メニューはUIの言語を渡します。路線の表も `format=xlsx` に答え、様式プリセットを `layout=` で受け取ります（[office-exports.ja.md](office-exports.ja.md)）。ほかのレポートはどちらの形式にも400を返します。協議会スナップショットのファイルは `GET /api/snapshots/{id}/export?format=xlsx|pptx&lang=` から出ます（[snapshots.ja.md](snapshots.ja.md#officeファイル)）。どちらのルートも、イベントループの外でファイルを作ります。

`pipeline/reports/council_layout.py` が、レポートをセルとスライドに割り付ける唯一の場所で、見出しはすべて日本語と英語があります。協議会独自の様式は、ここで変えます。

- **ブック**（XlsxWriter）。どのシートも先頭にヘッダーのブロックを置きます。文書、事業者、期間、フィルタ、方式のバージョン、スナップショットならそのIDと時刻、数字を計算した時刻、データのクレジットです。シートは、表計算の数式から参照できる、変わらないASCIIの名前を持ちます。
  - `summary`: 見出しの文、数字（ラベル、値、単位）、路線軸のセクション以外のレポート文のすべての注記。
  - `corridors`: 「路線軸」のセクションの2つの表と、そのセクションの注記。表は `formatter.council_corridor_tables` から作り、CSVの表もここから書きます。セクションができる前に取ったスナップショットでは省かれます。
  - `definitions`: `DefinitionMeta` の刻印。方式のバージョン、作成時刻、出典、値の基準、読み手向けの名前とコードで示した定時の窓、そして有効な時刻表と出典の内訳を表で示します。
  - `comparability`: 事業者一覧の判定、その数字としきい値、または判定がないという1行。

  `routes` や `by_hour` のシートはありません。協議会文書には路線の表も時間別の数字もないためです。ライブ画面が管理者に見せる系統の評価は、ファイルに入りません。
- **数値。** 数字は数値のセルです。不明、または伏せる数字（読み取れなかった計画、フィードが測れない率、条件が伏せる路線軸の数字）は、0ではなく空のセルで、シートがそれを述べます。
- **事業者全体。** 定時の数字は絞るが計画と運行の数字は絞らないフィルタ（画面の `plannedIsWider`）のもとでは、それらの数字と判定に、画面と同じく 事業者全体 / "whole agency" のラベルが付きます。
- **理由。** 判定や路線軸の場所の理由は、レスポンスが運ぶしきい値を引用するので、スナップショットのファイルは判定に使ったしきい値を述べます。
- **スライド**（python-pptx、追跡されるテンプレート `pipeline/reports/templates/council.pptx` の上、ニュートラルなグレーの16:9、[office-exports.ja.md](office-exports.ja.md#スライドのテンプレート)）:
  - 見出し、その数字のタイル、タイルとしての比較の判定。
  - 各路線軸の場所でのその事業者の数字（先頭の10件、ラベル付き）と、その下にセクションの注記、またはセクション自身の言葉（先頭の14行、その後に `corridors` シートへの案内）。
  - 定義と注意点。比較の判定を先頭に置くので、上限で落ちません（先頭の14件の注記、その後に `summary` シートへの案内）。

  各スライドのフッターは、方式のバージョン、スナップショットならそのID、そしてライセンス付きのデータのクレジット全体を載せます。
- **安全性**（`api/office_files.py`）。事業者、路線軸、場所、時刻表の名前は、フィードと管理者から来ます。ブックのテキストのセルはすべてCSVの `inert` ルールを通り、XlsxWriterの数式とURLの検出をオフにした文字列として書かれるので、数式、外部参照、ハイパーリンクになりません。サーバーが発行する識別子（方式のバージョン、スナップショットID）は文字列としてそのまま書きます。XMLが保持できない文字は落とし、1つのセルは最大4,000文字、路線軸の表は最大5,000行です。

## リクエストの経路

| フロントエンドのフック（`frontend/src/api/hooks.ts`） | エンドポイント | データの出どころ |
|---|---|---|
| `useReport(agencyId, "trend", ctx)` | `GET /api/{agency_id}/reports/trend`（`api/routers/reports.py: get_report`） | `pipeline/reports/rankings.py: compute_trend_series()`。既定では事前集計の `agg_daily_trend`、`time_band` で絞ったリクエストではClickHouseのライブスキャンに切り替わります。分析タブの `trend` レポートと、質問タブの `trend` ツールが呼ぶのと同じ関数です。 |
| `useReport(agencyId, "ranking", ctx)` | `GET /api/{agency_id}/reports/ranking`（`api/routers/reports.py: get_report`） | `pipeline/reports/rankings.py: compute_ranking()`。`trend` と同じ、`agg_*` の高速経路とライブへの切り替えの仕組みです。エンドポイントの既定の観測数の下限（レスポンスの `reliable_min_samples`）を使い、セクションが表の下でそれを述べます。観測が少ない系統を含められるのは路線画面の順位です。 |
| `useAgencies()`（セクション見出しの現在の事業者の表示名にだけ使用） | `GET /api/agencies`（`api/routers/agencies.py`、`/api/{agency_id}` の配下ではありません） | Postgresの静的な事業者メタデータ。 |

保存した分析の読み取りと削除と、CSV/PNG/共有リンク/印刷の操作は、完全にクライアント側です。自分でリクエストを出さず、すでにメモリにある `trend`/`ranking` のデータを読みます。

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/SavedExportTab.tsx` | レポートのシェル。1つの見出し、`doc` のストリップ、`view` から `doc` への置き換え、各文書がどの画面を描画するか |
| `frontend/src/tabs/ReportsHomeTab.tsx` | 期間のまとめと保存ビュー。期間のブロック（平均遅延、3つの数字、その根拠、日別のグラフとそのスパイク）、最も遅い10系統、保存した分析の一覧 |
| `frontend/src/components/reportsActionsSlot.ts` | `ReportsActionsSlotContext`。期間のまとめが書き出しメニューを描画する、レポートの見出しの横の場所 |
| `frontend/src/components/ExportMenu.tsx` | ヘッダーの書き出しメニュー。グラフのPNG、まとめたCSV、画面がエンドポイントを指定するときのサーバーのExcelとPowerPointのファイル、共有リンク、印刷、画面が提供するときの管理者の固定スナップショット（[snapshots.ja.md](snapshots.ja.md)） |
| `frontend/src/components/PrintFrame.tsx` | 印刷物が足すもの。`PrintFrame` のヘッダー（事業者とスコープ）とフッター（印刷時刻と、画面独自の行の枠。管理者の協議会レポートの印刷はここにスナップショットのリンクを置きます、[snapshots.ja.md](snapshots.ja.md#紙に印刷する)）、末尾の `PrintCredit` のデータ出典のクレジット |
| `frontend/src/components/dataSources.ts`、`dataSources.json` | オープンデータの出典リスト、`dataSourceOf`（フィードURLから出典へ）、`creditText`（URL付きのプレーンテキストにしたクレジット） |
| `frontend/src/routes/destinations.ts` | `savedTarget`（`view` から `doc` へ）と、この画面から出る `routeHref`/`routesHref`/`reportHref` のリンク |
| `frontend/src/components/analysis/PeriodChart.tsx` | 日別の平均遅延の推移グラフ |
| `frontend/src/components/analysis/savedAnalyses.ts` | ブラウザ内の保存した分析の読み取りと削除 |
| `frontend/src/components/analysis/csv.ts` | `downloadCsv()`。この画面が路線の個別ページ、ライブ、質問と共有するブラウザ側のCSVダウンロード（`AnalysisTab` の画面はAPIの `?format=csv` へリンクします） |
| `frontend/src/components/DefinitionMetaBlock.tsx` | 定時/遅れの定義メタデータのブロックを描画 |
| `frontend/src/components/scope/ScopeBar.tsx` | スコープバーとそのポップオーバー |
| `frontend/src/api/hooks.ts` | `useReport`、`useAgencies` |

**バックエンド**

| ファイル | 役割 |
|---|---|
| `api/routers/reports.py` | `GET /reports/{report_type}`（分析タブと共有） |
| `pipeline/reports/rankings.py` | `compute_trend_series()`、`compute_ranking()` |
| `pipeline/reports/definition.py` | すべてのレポートの `definition` フィールドに解決される定義メタデータ |
| `pipeline/data_sources.py` | `credit_line`。レポートCSVの前書きが終わるデータ出典のクレジット |
| `pipeline/analyze.py` | このタブが読む `agg_daily_trend` と順位の集計を作る |

## 手動での確認方法

**自動テスト:**

- フロントエンド: `frontend/src/components/analysis/workflows.test.tsx`（`ReportsHomeTab` と `RouteAnalysisTab` を実際のルートでまとめて描画し、保存した分析がその系統の個別ページを開くことを含む）、`frontend/src/tabs/ReportsHomeTab.test.tsx`（確認する系統から個別ページへのリンクと、路線の表と「時間」の推移へのスコープ付きリンク）、`frontend/src/tabs/SavedExportTab.test.tsx`（`doc` のビュー、1つの見出し、期間のまとめにだけある見出しの横の操作、`view` から `doc` への置き換え）。
- バックエンド: `tests/api/test_reports.py`、`tests/unit/test_reports_rounding.py`（どちらも分析タブと共有します。両方が同じ `/reports/{report_type}` エンドポイントを読むためです）。

**手動の操作確認**（`make serve` + `make frontend-dev`）:

1. `make bootstrap && make serve`（+ `make frontend-dev`）。先にデータを読み込んで分析します。`make fetch-ingest`（または `ingest_live` の前に `make load_static`）、そのあと事業者に対して `make analyze` です。これらは書き込むので、共有の開発用データベースではなく、自分のデータベースに向けて実行してください（`AGENTS.md` の Hard rules を参照）。
2. レールの「レポート」をクリックします。URLは `/agencies/:agencyId/reports` になり、推移グラフと確認する系統の表が表示されるはずです（データがなければ空の状態）。
3. スコープバーの期間・曜日・時間・系統を変えます。2つのセクションが取得し直されるはずです。
4. 確認する系統の表の系統をクリックします。同じフィルタを保ったまま、その系統の個別ページ `/agencies/:agencyId/routes/<route_code>` に移るはずです。
5. グラフの下の「<日付>を「時間」で見る」（日が挙がっていないときは「日別・時間帯別の推移を「時間」で見る」）をクリックします。同じフィルタで、期間を挙げた日に絞って `/agencies/:agencyId/time?report=trend` に移るはずです。「すべての系統を路線の表で見る」をクリックすると、同じフィルタの路線の表が開き、先頭の行がこの一覧になるはずです。
6. セクションに独自のダウンロードボタンがないことを確かめます。レポートの見出しの横の「書き出し」メニューを開き、「ダウンロード」の下で「CSV（.csv）」を選ぶと、順位付きの全系統を含む1つのファイルが、「PNG画像」を選ぶと推移グラフの画像が得られるはずです。
7. 「書き出し」メニューで「共有リンクを作成」を選びます。クリップボードへのコピーの確認が出るはずです。URLを新しいタブに貼り付け、同じフィルタが読み込まれることを確かめます。
8. 「書き出し」メニューで「印刷 / PDFで保存」を選びます。ブラウザの印刷ダイアログが開くはずです。
9. 「保存した分析」のビュー（URL `/agencies/:agencyId/reports?doc=saved`）に切り替えます。このブラウザが以前この事業者用に保存したブックマークが表示され、それぞれが保存したフィルタ付きでその系統の個別ページへリンクし、注記が条件を残す場所として「保存したビュー ▾」を案内するはずです。1つ削除して、消えることを確かめます。

## i18n

- 期間のまとめと保存ビューの文字列は `design` のi18n名前空間（`frontend/src/i18n/design.ts`、`useTranslation("design")` で読み込み）から来ます。画面の見出しと `doc` のストリップは `frontend/src/i18n/locales/{ja,en}.json` の `saved.*` を使います。`docs/features/route-analysis-tab.md` のi18nの節が、その `ja`/`en` のキーの対応と文言の確認方法を説明します。
- すべてのレポートのレスポンスは、`docs/features/analysis-tab.md` の「定義の刻印」の節にある同じ `definition` ブロックを運びます。このタブは、そのロジックを重複させず、共有の `DefinitionMetaBlock` コンポーネントを通して描画します。
