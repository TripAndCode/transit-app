# 調査ノート（Ask タブ）

[English](ask-tab.md) | 日本語

調査ノート（英語表記は nav の「Notebook」、日本語では常に 調査ノート で、短縮形はありません）は、事業者の遅延データについて、用意された決定的な分析をカードから実行し、保存した調査（スレッド）として残す画面です。エクスポートと停留所ごとの根拠も備えます。自由文の質問への回答は約束しません。任意の LLM によるフォローアップはありますが、そのキルスイッチ（`ASK_FOLLOWUP_ENABLED` と `ASK_LLM_ENABLED`。`pipeline/flags.py` を通して読みます）とユーザーごとの承認で制御され（「LLM を使える人」を参照）、画面の主役にはなりません。カードは分析で、保存したスレッドは調査です。ユーザー向けの文言は「ノート」と呼びますが、ルート、コンポーネント、エンドポイント、i18n キー（`ask.*`、`nav.ask`）、テーブルは `ask` の名前を保ちます。アーキテクチャの要約は `docs/architecture.ja.md` の「調査ノートと LLM」にあり、この文書はそれをファイル単位の詳細で補います。

## 開き方

- ルート: `/agencies/:agencyId/ask`。`frontend/src/main.tsx` に登録されています（`React.lazy` で読み込みます）。既定の着地タブでは**ありません**。`agencies/:agencyId` だけの URL は `pulse`（`frontend/src/main.tsx`）へ移動し、`frontend/src/components/OnboardingGate.tsx` は、初回または記憶済みの事業者選択を `/agencies/{id}/pulse` へ転送します。調査ノートへは、レールの「調査ノート」リンク、コマンドパレットの「調査ノート」項目、または `g q` のコードから入ります。
- 入口: 調査ノートは `SIDEBAR_NAV_ITEMS` の 7 つの行き先には入りません。レールでは、それらの下に別の破線のリンクとして表示します（`frontend/src/components/SidebarLineMap.tsx`）。ラベルは名前だけで、旅程検索に見えてしまう「乗換」のタグは付けません。コマンドパレット（⌘K、`frontend/src/components/RailSearch.tsx` のレールの検索 `RailSearch`、スマートフォンではシェルのストリップの検索ボタン）は、「移動」グループで、レールの行き先の後に調査ノートを並べます（`frontend/src/components/paletteNavTargets.ts` の `GO_TO_TARGETS`、i18n キー `nav.ask`。「Notebook」／「調査ノート」）。すべての事業者の画面の上にあるシェルのストリップ（`frontend/src/components/ShellStrip.tsx`）は、事業者の選択、その画面のスコープバー、右端のデータの鮮度チップ（`frontend/src/components/DataFreshness.tsx`）を持ちます。鮮度チップは事業者の `latest_data_date` と最新のライブの読み取りを示し、両方を説明するパネルが付きます（`topbar.freshness.*`）。スマートフォンでは、ストリップの先頭が事業者の選択の代わりに検索ボタンになります。スマートフォンでは、調査ノートに下部のタブはありません（下部のタブは概況、路線、時間、レポートで、続いてその他）。`frontend/src/components/Sidebar.tsx` のその他のシートに並びます。
- 最上位のコンポーネント: `frontend/src/tabs/AskTab.tsx`。スレッドの選択、共有の絞り込みのコンテキスト（日付範囲／曜日／時間帯／サービス／系統）、メッセージの送出、初回ログイン時の匿名から認証済みへの会話の移行を持ちます。

ユーザーに見えるもの、できること:

- **空のスレッド（着地の状態）** — ページの見出しが調査ノートの答える問いを示し、その下の1行が、分析をどの条件で実行するかを述べます（`frontend/src/tabs/ask/notebookConditions.ts` がスコープバーの条件を文にします。条件を変えられるのはスコープバーだけです）。このページには質問を打ち込む欄がありません。左の列が `frontend/src/tabs/ask/AskLandingCards.tsx`、右の列が「これまでの調査」（`frontend/src/components/ThreadSidebar.tsx`）で、過去の調査が、新しい調査を始める分析の横に並びます。`buildCardTemplates()`（`frontend/src/components/askCardTemplates.ts`）がテンプレートを定義し、それぞれにアプリのアイコンセットの線画アイコンを付け、`needsRoute()` で2つの区画に分けます。
  - 「すぐに実行できる分析」: 系統が不要なテンプレート（「遅延の大きい系統 Top-N」／`top_delay`、「定時率ランキング」／`ontime_rank`）。それぞれに、既定の設定で何が返るかの1行の説明（定時率のほうは、最も定時でない系統を先頭に並べます）と、送出する「実行」ボタンが付きます。
  - 「系統を選んで実行する分析」: 系統が必要な5つのテンプレート（「経路ごとの全停留所を見る」／`stop_patterns`、「どの停留所で遅れが大きい？」／`stop_hotspots`、「系統の遅延推移」／`route_trend`、「平日 vs 土日祝」／`weekday_vs_weekend`、「系統の概況」／`route_overview`）が、1つの系統ピッカーを共有します。ボタンは系統を選ぶまで無効で、選んだ後は、その系統について既定の設定で分析を実行します。スコープバーが系統を挙げているときは、ピッカーはその系統だけを示し、1系統だけのときは選ばなくてもその系統で実行します（`effectiveRoute`）。系統のツールには、選んだ系統をスコープの系統と重ねるものと、置き換えるものがあるので、スコープの外の系統では分析どうしの数値が食い違うためです。曜日とダイヤはスコープバーに従い、カードは日種別を選びません。ただし「平日 vs 土日祝」は平日と土日祝を自分で分けるので（`_day_type_ctx`、`pipeline/reports/rankings.py`）、バーの曜日とダイヤを使いません。
- **開いた調査** — 見出しの上の「← これまでの調査」ボタンで着地に戻ります。調査の結果の横には一覧を表示しないので、結果はページの幅を使えます。
- **別の分析を始める** — 開いた調査の結果の後にあるボタンで、着地に戻り、調査の条件を次の新しいスレッドに引き継ぎます。そこから始めた分析は、同じスコープの新しい調査になります。
- **結果** — `frontend/src/tabs/ask/InvestigationCanvas.tsx`。選択したステップの質問を見出しにし、その横に、答えたときの条件をタグで示し（`resultConditions.ts`）、書き出しのメニューを1つ置きます。アシスタントのメッセージは `frontend/src/tabs/ask/MessageList.tsx` と `frontend/src/tabs/ask/RichResult.tsx` を通して描画します（`result.kind` に応じて table／kv／chart）。要約の下の1行が、結果の根拠を述べます（`resultScope.ts`）。もとになる観測の数、値が何か、数値が定時率のときは何を定時とするか、どの読み取りを除いたか、複数のポーリングで見えた停留所のイベントをどう数えるか、手法のスタンプです。順位の棒は、遅延の系列の色を使います。
- **次に見る** — `frontend/src/tabs/ask/nextStepChips.ts`。カードの回答の下のチップです。系統の回答は地図で開きます。「朝ピークだけで見る」、推移なら「週ごとで見る」「月ごとで見る」、そして「前の期間と比べる」は、同じ分析を、結果が答えたときの条件（メッセージの `conditions`）で、スレッドの現在の条件ではなく、もう一度実行します。新しい回答は、その変更だけが異なります。比べるときは、答えた期間を、その長さを週単位に切り上げた分だけ前へずらします。2つの期間は重ならず、同じ曜日を含みます。日ごとのチップはありません。推移の置き場である「時間」の画面が日ごとに描くためです。
- **出どころ** — `frontend/src/tabs/ask/ResultProvenance.tsx`。結果の後の、畳んだ開閉1つに、調査のステップ（前のステップに戻る道）と、表示した回答ごとの経路（SQL か AI か）、行数、集計、確からしさ、`DefinitionMeta`、記録したツール・引数・結果の JSON をまとめます。
- **質問の置き場へのリンク** — どのカードの回答も、別の画面にも表示される数値なので、末尾にその画面へのリンクを付けます（`frontend/src/tabs/ask/cardHome.ts`）。ランキング、定時、平日・休日のカードの末尾には「「路線」で開く →」または「「比較」で開く →」、推移カードには「日ごとの推移を「時間」で見る」を付けます。問いに全面的に答える画面です（`analysis-tab.md` ▸ One home per question）。系統の概況カードはその系統のページを、停留所パターンまたはホットスポットのカードはそのページの停留所の横棒（`sub_tab=stops`）を開きます。同じスコープでの各停留所の平均遅延を、停留所パターン 1 つずつ示すものです。カードの引数には系統ピッカーが選んだ系統コードが入るので、そのコードがページのパスになります。
  - リンクが持つスコープは、カードが答えたときのスコープで、スレッドの現在の絞り込みではありません。カードのテンプレートは日付を送らないので、期間、系統、曜日、時間帯、サービスは、メッセージの `conditions` から来ます。`conditions` は `_run_card`（`api/routers/conversations.py`）が、送出した絞り込みから記録します。カード自身の `from_date`/`to_date` は、送出時と同じく、それらに優先します。カード自身の系統は、リンクをその系統に絞ります。`service_type` を持つ保存済みの Top-N カードでは、それが`_SERVICE_TYPE_MAP`（`pipeline/query/tools.py`）が対応づけるとおり、サービスの絞り込みを置き換えます。
  - 保存済みのカードで、メッセージに期間の記録がないものにはリンクがありません。画面の既定の日数へのリンクでは、別の数値が表示されてしまうためです。
  - ランキングのリンクは `sparse=1` を設定するので、路線テーブルは既定の 100 ではなく、すべてのランキングカード（5 分超のカードを含む）が適用する下限 `MIN_GROUP_SAMPLES`（21）で順位を付けます。名前を挙げた系統のランキングカードは、挙げられた廃止済みコードや遅延ゼロの系統を一覧に出す（`left_out_unless_named`）ので、そのリンクも `retired=1` と `zero_delay=1` を設定します。比較のボードにはそのような切り替えがないので、廃止済みの系統を挙げた平日・休日のカードは、その系統のないボードへリンクします。ランキングカードは順序を保ち（`best_first`）、定時のカードの `threshold_min` は、スコープの遅れの許容幅になり、早発はすべて定時に数えます。ツールがそう数えるためです。
  - 「時間」の推移は日ごとなので、週ごとや月ごとの推移カードのリンクは、自分の粒度を約束せず「日ごと」と述べます。
  - 1 つの系統の日種別ごとの内訳（`compare_segments`、`dimension="service_type"`）には置き場がなく、リンクもありません。
- **結果のエクスポート** — 見出しの書き出しのメニュー（`ExportMenu`）。結果に系列があればそのグラフの PNG、表の回答ごとの CSV（`resultSnapshot.ts` の `resultTableCsv`）、選択したステップの JSON を出力します。どちらも、メッセージが期間とともに保持していれば、回答が実行された絞り込み（`historical_filter_ctx`）を記録し、古いメッセージには記録がないと述べます。CSV は、何が作ったかを記録するキーと値の行で始まり、最後が `data_source` です。UI の言語での事業者のオープンデータのクレジット（`useAgencyCredit`）で、フィードをカバーする出典がなければ省かれます。空行と表が続きます。
- **フォローアップの欄** — `frontend/src/tabs/ask/FollowupChipsRow.tsx`。自由文の入力欄と送信ボタンで、停留所が選ばれていればその停留所に、そうでなければツールの結果を持つ最新のアシスタントのメッセージに根拠を置きます。未選択の `route_stop_patterns` の結果では、代わりに停留所を選ぶよう促すメッセージ（`ask.evidence.select_to_ask`）を表示します。フォローアップが有効で（`useFollowupEnabled` フック。`GET /ask/followup-enabled` が enabled を返し、`/api/config` の `llm_enabled` が on）、ログイン中の呼び出し元が `llm_approved` のときだけ表示します（下の「LLM を使える人」を参照）。
- 現在の UI には**主となる自由文の入力はありません**。主な経路は、すべてパラメータ化したカード／チップのテンプレートです（`frontend/src/components/askCardTemplates.ts`）。自由文が現れるのは、フォローアップの欄だけです。
- 条件: 共有のスコープバー（`ScopeBar`、`frontend/src/components/scope/ScopeBar.tsx`。`analysis-tab.md` の「The scope bar」節を参照）は、開いているスレッドの `filter_ctx`、つまり期間、曜日、ダイヤ、時間帯、系統を表示・編集します。`frontend/src/tabs/ask/filterCtx.ts` の `threadScope`/`patchThreadFilter` を通し、保存された絞り込みは URL のスコープ自身のパーサーで読みます。スレッドが保存しない条件（停留所、方向、許容幅、早発の条件）は、スレッドが開いているかどうかにかかわらず使われず、既定値と異なれば灰色で表示されます。時刻は時間帯に譲り、時間帯がそれを使われないものとして示します。「リセット」で解除するまで続くのは、一日を帯に分けるどの画面とも同じです。スレッドが開いていないときは、バーが画面の URL のスコープをそのまま示し（`notebookScope`）、そうした条件の値も保ち、次の新しいスレッドの種にします（`rangeCtxToFilterCtx`）。条件の解除は URL に書き込み（`splitNotebookPatch`）、スレッドを開いていないときの編集は、スレッドの種になるまで画面にとどまります。開いているスレッドでは、編集のたびに保存し（`frontend/src/api/hooks.ts` の `useThreadFilter`）、会話のキャッシュのコピーを通して即座に表示します。保存の保留中は、再取得してもそのコピーが保たれます。保存は、スレッドごとに 1 つの統合セーバー（`frontend/src/api/threadFilterSaver.ts`）を通ります。再マウントを越えて残るよう、モジュールの状態です。保存が進行中のあいだは、より新しい編集がスレッドの次の保存を 1 件だけ待ち、それ以前の編集は置き換えられるので、編集が続いても PATCH は多くて 2 回、順序どおりで、最新で終わります。ログインしていない読者の編集は、localStorage への書き込みで、すぐに行われます。送出は `flush` を待ち、`flush` はスレッドの保存が済むと解決します。最後の保存が失敗していれば再送し、2 回目も失敗すれば、送出を止めて、提出全体の再試行を促します。送出を待つあいだは、バーが処理中とみなされ、2 度目の押下は何も送りません。スレッドを削除すると、待機中の保存を捨て、実行中の保存は無視し、エラーは出しません。再読み込みやタブを閉じると、進行中の保存が 1 件失われることがあります。スレッドは定時の許容幅を保存しないので、そのバーには許容幅のトークンがなく、保存したビューやピンもありません。質問を送っているあいだ、またはスレッドの保存を待つあいだは、トークン、リセット、開いているポップオーバーの操作が無効になります。

## リクエストの経路

**主となる（決定的、LLM なしの）経路 — ログインしたユーザー:**
`AskLandingCards` / 次に見るチップ → `AskTab` の送出ハンドラー →
`useCreateConversation` / `useAppendMessage`
（`frontend/src/api/hooks.ts`）→ `POST /api/{agency_id}/conversations`、続いて
`POST /api/{agency_id}/conversations/{cid}/messages`
（`api/routers/conversations.py: append_message_endpoint`）→
`pipeline.query.tools.dispatch` を直接呼びます。フロントエンドのテンプレートがすでに `tool`/`args` を与えるので、ルーターや LLM の段はまったく通りません。この経路は、カードのユーザーの吹き出しの要約も `ask_intent_cache` に、その行の `last_question` として、セーブポイント内で upsert します。`ask_intent_cache_enabled` の設定にかかわらず行います。このフラグが制御するのは LLM の段によるキャッシュの読み取りで、この書き込みではないためです。

**ログインしていない読者、同じテンプレート:** `useAppendMessage` の匿名の分岐は、`{tool, args, filter_ctx}` を付けて `POST /api/{agency_id}/ask/card`（`api/routers/conversations.py: run_card_endpoint`）を呼びます。ログインした経路と同じカードの送出（`_run_card`。`cache_question` を渡さないので、意図キャッシュへの書き込みはなし）を行い、何も保存せず、アシスタントのメッセージのフィールドを返します。ブラウザはそれを localStorage のスレッドに保持します（`frontend/src/api/conversationsAnon.ts`）。

**保存したカードの手法スタンプ:** レポートが数値を計算するカードは、そのレポートの `DefinitionMeta` を持ちます。ツールが計算したスコープのもとで、数値より前に、`pipeline.reports.report_stamp.report_definition`（`render_report` が使う関数）で作ります。

| カードのツール | 付くスタンプのレポート |
|---|---|
| `top_n` `avg_delay` / `on_time_rate` / `worst_5min` | `ranking` / `on_time` / `worst_5min` |
| `on_time`（`on_time_rate`） | `on_time`。`threshold_min` は「最大 N 分遅れまで」の窓で、`compute_on_time` 自身の規則で読みます |
| `trend`（`time_series`） | エクスポート時（`format=csv`）の `trend`: 日ごとの系列だけ |
| `cmp_service`（`compare_segments`、`dimension="dow"`） | `compare_ranking` |

それ以外のツールは、どのレポートにもない数値を計算するので、スタンプを持ちません。ログインした読者のカードは `ask_conversation_messages.definition` に保存し、ログインしていない読者のカードは `/ask/card` が返したコピーを保持します。ログイン時の移行は、それを `DefinitionMeta` として検証して保存するか、捨てます。保存されたスタンプがないカード（列が `NULL`）には、スタンプが表示されません。結果の根拠の1行がそれを1文で述べ、出どころの開閉が、レポートの `DefinitionMetaBlock` でそれを描画します。

**自由文／自然言語の経路（ルール、次に LLM）** — `POST /api/{agency_id}/ask` から入ります。

1. `api/routers/ask.py: ask()` が `RangeCtx` を解決し、`is_follow_up()` を調べます（フォローアップの言い回しは、履歴を付けて LLM へ直行します）。履歴がなければ `needs_previous_turn()` を調べ、最初のターンでは答えられないフォローアップに `no_history` のプロンプトを返します。前の発言を指す言い回し（「さっき」、「同じ条件」）は常にそうです。続き（「もっと」、「次の50件」）は、ルーターが on でルールが答える場合を除きます。絞り込み（「降順」、「絞り込」、「さらに」、「別の」）は、自分の主題（路線、停留所、遅延、定時率などの交通の名詞や指標、または系統コード。「その路線」は数えません）を挙げる場合か、そのようなルールが答える場合を除きます。それ以外は通常どおり振り分け、ルーターが off なら LLM へ回します。続いて `needs_history()` を調べます（履歴があるとき、会話を指す質問、たとえば「その路線は？」で、自分の系統を挙げないものも LLM へ直行します。履歴がなければ通常どおり振り分けます）。その後、`pipeline/query/router.py: match_rules(question)` を呼びます。
2. **ルール**: `_RULES` の正規表現のリスト（例: 「遅延.*ワースト」→ `top_n`）。一致すれば `pipeline.query.tools.dispatch` で即座に送出します。
3. **LLM の段**: ルールに一致しなければ、`pipeline/query/chat.py: chat_with_tools(...)` が、`pipeline/query/tools.py` のツール利用の面を付けて、プロバイダーのラダー（`pipeline/query/llm_client.py`）を呼びます。`_call_llm` は最初に `ask_llm_enabled` のキルスイッチ（`ASK_LLM_ENABLED`。off なら `error_kind="disabled"` を返します）、次に呼び出し元の承認（下記）を調べます。ラダーの順序と構成は固定ではなく、**環境変数で設定**します。`CHAT_PROVIDERS`（カンマ区切り。`.env.example` は `gemini,openai` を同梱し、未設定時のコード側の後方互換の既定は `gemini` だけです）が `gemini` / `openai` から選びます。`openai` は対応しているが任意の有料の段で、最後に置く想定です。`ASK_CHAT_ALLOWED_PROVIDERS`（既定は未設定）は、この経路の厳格な許可リストで、`CHAT_PROVIDERS` と共通するプロバイダーがなければ、リクエストは失敗します。選ばれたツール呼び出しは、同じ方法で送出します。範囲外の質問には、提案つきの親切な断りを返します。API はプロバイダーのキーなしで起動します。その場合ラダーは空で、LLM を必要とするリクエストには「AI プロバイダーが設定されていません」のメッセージを返し、フォローアップは無効と報告し（`POST .../followup` は 503 を返します）、`/api/config` は `llm_enabled: false` を報告してフォローアップの欄を隠します。ここでの `llm_enabled` は `llm_available() and ask_llm_enabled` です。調査ノートのカードの送出（ログイン時と `/ask/card`）、スレッド、エクスポートにキーは要りません。
4. すべての経路は `dispatch()` → `pipeline/query/tools.py` の `_tool_*` ハンドラーに合流します。そのハンドラーが事前計算した `agg_*` テーブル（Postgres）を読むか、ライブの `updates`（ClickHouse）をスキャンするかは、絞り込みの狭さで一様に決まるのではなく、**個々のツール**によって決まります。
   - ランキング系 — `top_n`、`on_time`（`on_time_rate`）、`trend`（`time_series`）、`compare_segments` の `dimension="dow"` の分岐（`cmp_service` の別名が使います）— は、リポジトリ共通のパターンに従います。既定は `agg_*`（`agg_daily_trend` など）で、ライブの ClickHouse スキャンへ戻るのは、`time_band` で絞った、または狭いリクエストだけです（`pipeline/reports/rankings.py` の `compute_ranking`/`compute_trend_series` を参照）。
   - `route_stats`（`route_dow_breakdown`）、`compare_segments` の `dimension="service_type"` の分岐（`route_compare_service`）、`segment_hotspots`、`schedule_realism_segments`（`pipeline/query/tool_queries.py`）には、agg の速い経路が**まったくなく**、絞り込みにかかわらず、常に ClickHouse でライブの `updates` を読みます。
   - `schedule_realism` は、到着を送ることが確認された事業者については `agg_route_segment_runtime`（`pipeline/reports/segment_runtime.py`）を読み、それ以外のすべての事業者については、ライブの `schedule_realism_segments` のスキャンへ戻ります。
   いずれの場合も、結果は `ToolResult` になり、`render_tool_result()` がロケールごとの要約文字列を作ります。
5. `ask.py` は、`ASK_QUERY_LOG_ENABLED=false` でない限り、`pipeline/query/query_log.py: log_query()` で `ask_query_log` に記録します。

**利用ログ。** 調査ノートのカードを送出するたびに、同じキルスイッチのもとで `ask_query_log` に 1 行を書き込みます。`router_stage` は `card_signed_in`（`POST .../conversations/{cid}/messages`）または `card_signed_out`（`POST .../ask/card`）、`tool` は正規のハンドラー名（未知のクライアント名や別名は、ハンドラーの名前に解決されるか、NULL）、`success` は送出が空または失敗なら false、`latency_ms` は送出自体の所要時間です（ログインした読者のカードは、スレッドのトランザクションがコミットされて初めて成功と数えます）。フォローアップは、使った結果のツールの名前（その回答がツール由来でなければ NULL）を持つ `followup` の行を書き、`latency_ms` はモデル呼び出しの時間、数値ガードの判定は `numeric_guard_triggered` に入ります。`question` 列は、調査ノートのすべての行で空です。フォローアップの文面は、ユーザー自身の会話に残ります。（`POST /ask` の行、つまり stage が `rules`、`llm`、`no_history` のものは、質問の文面を持ちます。）調査ノートの行は、ユーザー ID、会話 ID、引数、文面を持ちません。書き込みはリクエストのトランザクションに従い、自身の失敗を握りつぶすので、記録がカードを失敗させたり、フォローアップの回答を失わせたりすることはありません。管理者の Ask 運用ページは、これらを直近 `DEFAULT_RANGE_DAYS` 日（JST）のツールごとの件数として報告します。

**フォローアップの経路**（LLM に根拠を置く、キルスイッチで制御）:
`FollowupChipsRow` → `useFollowup` →
`POST /api/{agency_id}/conversations/{cid}/followup`
（`api/routers/conversations.py: followup_endpoint`）→
`pipeline/query/followup.py: answer_followup()` — 直前のツールの結果のシリアライズされたデータだけから答えます（ツールを再送出することはありません）。

**Ask に隣接する、ほかのエンドポイント:** `GET /ask/followup-enabled`（`api/routers/conversations.py`）— `{enabled, max_question_chars}`。`useFollowupEnabled` を動かします。`enabled` は、`ask_followup_enabled` かつ `ask_llm_enabled` かつ、`ASK_FOLLOWUP_PROVIDERS`（既定は `gemini,openai`）が許すプロバイダーが少なくとも 1 つ、のときです。これが false のとき、`POST /followup` は、`403 llm_not_approved` の確認より前に、`503 followup_disabled` を返します。

## LLM を使える人

LLM を使うには、管理者が `users.llm_approved` フラグを設定した、ログイン中の呼び出し元が必要です。LLM を使う 2 つの面は、1 つの構造的な理由から、別々の場所でこれを強制します。

| 面 | ゲートが働く場所 | 拒否された呼び出し元に見えるもの |
| --- | --- | --- |
| `POST /conversations/{id}/followup` | ハンドラーの先頭の `require_llm_approved(user)`（`api/security.py`） | `403 llm_not_approved` |
| `POST /ask` | `chat_with_tools` の `_call_llm`（`pipeline/query/chat.py`）の内側。ルーターが渡す `llm_approved` 引数を通します | 正直に縮退した回答を伴う `200` |

`/ask` は、フォローアップのようにリクエスト全体を最初に拒否することはできません。正規表現のルールは、LLM なしで多くの質問に答え、そうした質問は、ログインの有無を問わず、すべての呼び出し元に開かれたままです。そこで、フラグはオーケストレーターへ渡され、LLM の呼び出しだけを遮断し、どのプロバイダーにも触れる前に `error_kind="not_approved"` を返します。匿名の呼び出し元にはユーザー行がないので、ルーターは `llm_approved=False` を渡します。ルールだけが使えます。

管理者は `PATCH /api/admin/users/{uid}` でフラグを切り替えます。値が実際に変わったときは、`login_events` に `llm_approved_changed` の行が書かれます。

承認が、予算管理のすべてです。承認された呼び出し元の LLM 呼び出しは、すべてのルートが共有する一般的な 1 分あたりのレート制限（`api/middleware/ratelimit.py` の `DEFAULT_LIMIT`）だけで制限され、1 日あたりの LLM の割り当てはありません。承認された呼び出し元の計量はユーザー行を鍵にするので、つまみを回すものではなく、別に作る仕組みです。

## 主なファイル

**フロントエンド**

| ファイル | 役割 |
|---|---|
| `frontend/src/tabs/AskTab.tsx` | Ask タブのシェル: スレッドと絞り込みの状態、送出の統括 |
| `frontend/src/tabs/ask/AskLandingCards.tsx` | 空のスレッドの着地：すぐに実行できる分析と、系統を選ぶ分析 |
| `frontend/src/tabs/ask/MessageList.tsx` | メッセージの吹き出しの一覧 |
| `frontend/src/tabs/ask/RichResult.tsx` | table／kv／series のツール結果を描画 |
| `frontend/src/tabs/ask/FollowupChipsRow.tsx` | フォローアップの自由文の欄 |
| `frontend/src/tabs/ask/filterCtx.ts` | `FilterCtx` と `RangeCtx` の相互変換の補助 |
| `frontend/src/components/paramPills/RoutePickerPill.tsx` | 着地の系統ピッカー |
| `frontend/src/components/askCardTemplates.ts` | 宣言的なチップのテンプレート（ツール、引数、i18n キー） |
| `frontend/src/components/ThreadSidebar.tsx` | 会話の一覧（匿名の localStorage とサーバーの両方） |
| `frontend/src/tabs/ask/filterCtx.ts` | スコープバーが読み書くスコープとしての、スレッドの `filter_ctx` |
| `frontend/src/api/hooks.ts` | すべての `/ask` と `/conversations` エンドポイント用の TanStack Query フック |
| `frontend/src/api/conversationsAnon.ts` | localStorage を使う匿名の会話ストア |

**バックエンド — API ルーター**

| ファイル | 役割 |
|---|---|
| `api/routers/ask.py` | `POST /ask`（ルール、次に LLM） |
| `api/routers/conversations.py` | 会話の CRUD、`POST /messages`（主となる決定的な送出）、`POST /followup`、`GET /ask/followup-enabled`、匿名の移行 |

**バックエンド — `pipeline/query/`**

| ファイル | 役割 |
|---|---|
| `router.py` | 正規表現 `_RULES` の送出判断（`match_rules()`）、`is_follow_up()`、`needs_previous_turn()`、`needs_history()` |
| `chat.py` | LLM の段のオーケストレーション、意図キャッシュの参照と upsert |
| `llm_client.py` | `CHAT_PROVIDERS` の順のプロバイダーのラダー（gemini/openai） |
| `tools.py` | ツールの仕様（`TOOLS`）、`dispatch()`、`render_tool_result()`、`_LOCALES` の文字列表 |
| `tool_queries.py` | 複数のツールハンドラーを支える SQL の補助 |
| `intent.py` / `intent_cache.py` | 正規の意図の署名とキャッシュ（`ASK_INTENT_CACHE_ENABLED`） |
| `conversations.py` | `ask_conversations`/`ask_conversation_messages` の DB アクセス |
| `followup.py` | LLM に根拠を置くフォローアップの回答器（`ASK_FOLLOWUP_ENABLED` と `ASK_LLM_ENABLED` のキルスイッチ、`ASK_FOLLOWUP_PROVIDERS`） |
| `labels.py` | `dow_label` と時間帯の表示の補助 |
| `meta_tools.py` | ハンドラーの対応表に併合される、`describe_data` 型のメタツール |
| `query_log.py` | `ask_query_log` の書き込み器（ルーター、カード、フォローアップの行）。`ASK_QUERY_LOG_ENABLED` で制御 |

## 手動での確認方法

**自動テスト:**

- バックエンドのルーターとパイプライン: `tests/query/test_router.py`（ルール）、
  `tests/query/test_chat_intent_cache.py`、
  `tests/query/test_chat_null_args.py`、
  `tests/query/test_chat_error_leakage.py`、
  `tests/query/test_llm_client.py`、`tests/unit/test_intent.py`、
  `tests/query/test_intent_cache.py`、`tests/query/test_meta_tools.py`、
  `tests/query/test_tool_queries.py`、
  `tests/query/test_tools_integration.py`、
  `tests/query/test_tools_locale.py`（`_LOCALES` の文字列をそのまま固定）、
  `tests/query/test_conversations.py`、
  `tests/unit/test_paraphrase_collapse.py`、
  `tests/query/test_query_log.py`、`tests/query/test_schema_linker.py`。
- API レベル: `tests/api/test_api_ask.py`（`/ask` のエンドツーエンド。ルールに当たったときのスキップ、ClickHouse の縮退、フォローアップの再振り分け、クエリログの書き込み、CSRF）、
  `tests/api/test_conversations.py`（フォローアップのエンドポイントとキルスイッチの挙動を含みます）。
- ゴールドセットの正規化のゲート: `tests/ask_eval/test_ask_eval.py` が `scripts/ask_eval.py` を呼び出し、`scripts/ask_eval.py` は `tests/ask_eval/gold_questions.jsonl` を読んで、各エントリの期待する引数が `canonicalize` で変わらないことを確かめます（`question` の文面は読まないので、ルーティングの網羅にはなりません）。
- これらの大半は、使い捨ての Postgres（`:5544`）と使い捨ての ClickHouse（`:8124`）の両方を必要とします。`RUN_CH_INTEGRATION=1` のブロックは `AGENTS.md` ▸ Tests を参照してください。省くと、ClickHouse 前提のテストが失敗せずに黙ってスキップされます。

**手動のクリックスルー**（`make serve` と `make frontend-dev`、または単一オリジンなら `make serve` のみ）:

1. `cp .env.example .env`。LLM の段を試すには、本物の `GEMINI_API_KEY`（任意で、`CHAT_PROVIDERS` に従い有料の代替として `OPENAI_API_KEY`）を設定します。キーがなくても API は起動します。`.env.example` は `ASK_FOLLOWUP_ENABLED=true` を同梱します（レジストリ自身の既定は off です）。そのため、管理者が `llm_approved` にしたログイン中のユーザーなら、そのままフォローアップの欄が使えます。キルスイッチを確かめるには `false` にします（欄が隠れ、`POST /followup` は 503 を返します）。`ASK_LLM_ENABLED=false` は、フォローアップを含むすべての LLM 呼び出しを止めます。
2. `make bootstrap && make serve`（FastAPI が `:8000`）、またはホットリロードのために `make frontend-dev` を加えて `:5173`（Vite が `/api` を中継します）。`make bootstrap` だけでは DB は空のままなので、クリックして確かめる前にデータを読み込まないと、どのカードも空の結果を返します。`make fetch-ingest`（または `ingest_live` の前に `make load_static`）を実行し、その事業者について `make analyze` を実行します。これらは `DATABASE_URL` が指すデータベースに書き込むので、自分のローカルまたは使い捨てのデータベースを指し、共有の dev には決して向けません（`AGENTS.md` ▸ Hard rules）。
3. アプリを開きます。既定のルートは概況に着きます（`/agencies/{id}/pulse`。初回または記憶済みの事業者選択もそこへ転送されます）。レールの検索をクリック（または ⌘K を押下）して「調査ノート」を選ぶと、`/agencies/{id}/ask` が開きます。`g` に続けて `q` を押すと、直接そこへ行けます。
4. 空のスレッドの着地の表示で、「すぐに実行できる分析」の分析（例: 「遅延の大きい系統 Top-N」）の横の「実行」を押します。順位付けの表を持つアシスタントの吹き出しが、すぐに表示されます（決定的な `conversations/{cid}/messages` → `dispatch` の経路で、LLM は使いません）。
5. 着地に戻り（「← これまでの調査」）、「系統を選んで実行する分析」で系統を選んでから「系統の遅延推移」を押します。推移のグラフの吹き出しが表示されます。
6. どの回答のあとでも（「経路ごとの全停留所を見る」では、停留所を選んだあとで）、フォローアップの欄に質問を入力して送信します。直前の結果だけに根拠を置いた、LLM による短い説明が表示されます。
7. 自然言語のルーターを直接試すには（テンプレートだけの現在の UI からは届きません）、API を直接呼びます。
   ```bash
   # `csrf_guard` rejects a POST with no Origin header (403 "origin required").
   # The session cookie is needed only for an LLM-grounded answer; see the
   # API example in docs/architecture.md.
   curl -X POST localhost:8000/api/1/ask \
     -H 'Content-Type: application/json' \
     -H 'Origin: http://localhost:8000' \
     -H 'Cookie: sid=<your session cookie>' \
     -d '{"question":"遅延ワースト10"}'
   ```
   `router_stage: "rules"` が返ります。本当に新しい質問や範囲外の質問は、`"llm"`（Gemini／OpenAI のキーが有効である必要があります）か、親切な断りを返します。
8. `ASK_ROUTER_ENABLED=false` にすると、すべての質問が LLM の段に回ります。`ASK_HISTORY_ENABLED=false` は、フォローアップの言い回し（「もっと」）の LLM への再振り分けを止めます。`ASK_LLM_ENABLED=false` は、LLM の段が無効として答えることを確かめます。

## i18n

- **フロントエンド**: Ask タブの文字列はすべて、`frontend/src/i18n/locales/{ja,en}.json` の `ask.*` 名前空間にあります（キーの対応は `npm run lint:i18n` で CI が検査します）。主なサブツリーは、`ask.landing.*`、`ask.card.*`（`ask.card.param.*` の選択肢のラベルを含みます）、`ask.dock.*`、`ask.followup_*`（フォローアップの欄のプレースホルダーと送信ラベル）、`ask.evidence.*`（停留所の根拠の表示と、フォローアップの欄で選択した停留所の文脈）、`ask.col.*`（表の列見出し）、`ask.build_labels.*`（カードの代替のユーザーの吹き出しの要約と、ビルダーのスキーマ UI）です。新しいテンプレートやパラメータには、両方のロケールファイルに対応するキーが要ります。
- **サーバー側**: `pipeline/query/tools.py` の `_LOCALES: dict[tuple[str, str], str]` が、ツールのハンドラーが出しうるユーザー向けの文字列をすべて持ち、`(template_name, locale)` をキーに `ja`/`en` の組になり、`_summary(template, lang, **vars)` 経由で使われます（要求されたロケールがなければ `ja` に戻ります）。`pipeline/query/followup.py` は、独自のハードコードされた `_SYS_PROMPT_JA`/`_SYS_PROMPT_EN` のシステムプロンプトを持ちます（`_LOCALES` にはありません）。ロケールは、HTTP 層（`api.deps.get_locale`、Accept-Language ヘッダー、既定は `ja`）から `ask.py` → `dispatch(..., locale=locale)` / `chat_with_tools(..., locale=locale)` → すべての `_tool_*` ハンドラーと `render_tool_result()` へ流れます。`tests/query/test_tools_locale.py` は `_LOCALES` の値をそのまま固定するので、テンプレートを編集するときは、`ja` と `en` の両方のエントリとそのテストを更新する必要があります。
