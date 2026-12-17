# 調査ノート（Ask タブ）

[English](ask-tab.md) | 日本語

調査ノートは、1つの事業者の遅延データについて、用意済みの分析をカードから実行し、調査として残す画面です。自由文が LLM に届くのは、追加の質問の欄と `/ask` API だけで、どちらもキルスイッチと管理者の承認を通ります。カード、追加の質問、LLM の経路やその関門を変える前に読んでください。

画面の文言は「調査ノート」です。ルート、エンドポイント、コンポーネント、i18n キー（`ask.*`）、テーブルは `ask` の名前のままです。短い説明は `docs/architecture.md` ▸ "Notebook and the LLM" にあります。

## 画面

`/agencies/:agencyId/ask` は、最初に開く画面ではありません。レールの「調査ノート」のリンク（7つの行き先の下）、コマンドパレット、`g q` のキー操作、スマートフォンでは「その他」シートから開きます。

質問を入力する欄はありません。最初の画面は、左にカード、右に「これまでの調査」を並べます。見出しの下の1行が、分析を実行するときの条件を示します。条件を変えられるのはスコープバーだけです。

| 区分 | カード | 必要なもの |
|---|---|---|
| すぐに実行できる分析 | 遅延の大きい系統 Top-N（`top_delay`）、定時率ランキング（`ontime_rank`） | なし |
| 系統を選んで実行する分析 | `stop_patterns`、`stop_hotspots`、`route_trend`、`weekday_vs_weekend`、`route_overview` | 共通の系統選択で選んだ系統 |

- **系統選択**: スコープで系統を指定しているときは、その系統だけを選択肢に出します。スコープが1系統なら、選ばなくてもその系統で実行します。系統のツールには、選んだ系統とスコープの系統の共通部分を取るものと、スコープの系統を置き換えるものがあります。スコープ外の系統を選べると、分析どうしの答えが食い違ってしまいます。
- **日**: どのカードも、日とダイヤをスコープバーから取ります。例外は「平日 vs 土日祝」だけで、自分で日を分けます（`pipeline/reports/rankings.py` の `_day_type_ctx`）。
- **結果**: その手順の質問を見出しに、実行した条件をタグにし、書き出しメニューを置きます。要約の下の1行が根拠を示します。観測数、値の意味、定時の数え方、除いた記録、同じ停留所の通過を何度もポーリングしたときの数え方、手法の情報です。
- **次の一手**: 答えの下のチップは、同じ分析を、その答えを出したときの条件でもう一度実行します。スレッドの今の条件ではありません。そのため新しい答えは、チップが変えた点だけが違います。「前の期間と比べる」は、期間の長さを週単位に切り上げた分だけさかのぼります。2つの期間は重ならず、同じ曜日を含みます。
- **経緯**: 折りたたみの欄に、調査の手順と、答えごとの経路（SQL か AI か）、`DefinitionMeta`、記録したツール・引数・結果を収めます。
- **書き出し**: グラフの PNG、表ごとの CSV、手順の JSON です。どれも、その答えを出したときの条件を記録します。CSV のキーと値の前書きは、事業者のオープンデータのクレジット（`data_source`）で終わります。

### 質問の置き場へのリンク

カードの数字は、どれもほかの画面にも出ている数字です。そのため各答えの最後に、その画面へのリンクを置きます（`frontend/src/tabs/ask/cardHome.ts`）。

- 順位、定時率、平日と土日祝のカードは、「路線」か「比較」を開きます。
- 推移のカードは、「時間」の日別の推移を開きます。
- 系統の概況のカードは系統のページを、経路ごとの停留所や遅れの大きい停留所のカードは、そのページの停留所の棒グラフ（`sub_tab=stops`）を開きます。

リンクは、カードを実行したときのスコープを引き継ぎます。

- 期間、系統、曜日、時間帯、ダイヤは、メッセージの `conditions` から取ります。`_run_card` が実行時に記録したものです。カード自身の日付と系統は、こちらより優先します。
- 保存したカードで、メッセージに期間の記録がないものにはリンクを付けません。画面の既定の期間を開くと、別の数字が出てしまうからです。
- 順位のリンクは `sparse=1` を付けます。そのため「路線」は、順位のカードがすべて使う下限 `MIN_GROUP_SAMPLES` で順位を付けます。系統を指定した順位のカードはそれらの系統を一覧に含めるので、`retired=1` と `zero_delay=1` も付けます。
- 定時率のカードの `threshold_min` は、スコープの遅れの許容幅になり、早発はすべて定時として数えます。ツールと同じ数え方です。
- 「時間」の推移は日別なので、週別や月別の推移のカードのリンクには「日別」と書きます。
- 1系統を日種別で分けたもの（`dimension="service_type"` の `compare_segments`）には、置き場もリンクもありません。

### 条件と保存

- スコープバーは、開いているスレッドの `filter_ctx`（期間、曜日、ダイヤ、時間帯、系統）を編集します。スレッドは停留所、方向、許容幅、早発の条件を保存しないので、これらは使わず、変えるとグレーで表示します。
- 編集は、そのたびに保存します。スレッドごとに1つの保存役（`frontend/src/api/threadFilterSaver.ts`）が、続けて行った編集を、最新の編集で終わる順番どおりの PATCH 2回以内にまとめます。カードは、その保存が終わるまで待ってから実行します。
- ログインしていない読者のスレッドは localStorage（`frontend/src/api/conversationsAnon.ts`）に残り、ログインするとサーバーへ移ります。

### 追加の質問の欄

唯一の自由文の入力欄です。追加の質問が有効で（「キルスイッチと停止の条件」を参照）、ログインした呼び出し元が承認されているときだけ表示します。選んだ停留所があればそれを、なければツールの結果を持つ最新の答えを根拠にします。

## リクエストの経路

### カード: モデルを使わない

カードは `tool` と `args` を指定しているので、ルールと LLM を通らず、`pipeline.query.tools.dispatch` へ直接進みます。

- **ログイン中**: `POST /api/{agency_id}/conversations` の後、`POST /api/{agency_id}/conversations/{cid}/messages`（`append_message_endpoint`）を呼びます。答えは調査に保存します。`chip_id` を指定したリクエストには 410 を返します。
- **未ログイン**: `POST /api/{agency_id}/ask/card` が同じ `_run_card` を実行します。何も保存せず、ブラウザが保持するメッセージを返します。
- ログイン中のカードは、要約を `last_question` として `ask_intent_cache` にも upsert します。セーブポイントの中で行い、`ask_intent_cache_enabled` の値には左右されません。このフラグが止めるのは LLM の段でのキャッシュの読み出しで、この書き込みではありません。

レポートでも計算する数字を出すカードは、そのレポートの `DefinitionMeta` を持ちます（`pipeline.reports.report_stamp.report_definition`）。

| カードのツール | 持つ定義 |
|---|---|
| `avg_delay` / `on_time_rate` / `worst_5min` の `top_n` | `ranking` / `on_time` / `worst_5min` |
| `on_time` | `on_time`。`threshold_min` は「N分以内の遅れ」の窓 |
| `trend` | 書き出しと同じ `trend`。日別の系列だけ |
| `cmp_service`（`dimension="dow"` の `compare_segments`） | `compare_ranking` |

ほかのツールは、どのレポートも計算しない数字を出すので、定義を持ちません。

### 自由文: `POST /api/{agency_id}/ask`

`api/routers/ask.py: ask()` は質問を1つ受け取り、答えが出た段で止まります。

1. **検査**: 最初に `csrf_guard` と共通のレート制限を通します。空の質問には 400 を返し、質問は500文字までです。履歴は直近の3往復だけを使います。
2. **履歴による振り分け**（`ask_history_enabled` がオンのとき）
   - 履歴があるとき、続きを求める言い方（`is_follow_up`、例: もっと）や、系統を自分で挙げずに前を指す質問（`needs_history`、例: その路線は？）は、そのまま LLM へ進みます。
   - 履歴がないとき、最初の質問では答えられないもの（例: さっき、同じ条件）には、`needs_previous_turn` が段 `no_history` で答えます。
3. **ルール**（`ask_router_enabled` がオンのとき）: `match_rules`（`pipeline/query/router.py` の `_RULES`）が、決まった言い方をツールに対応させます。例えば 遅延.*ワースト は `top_n` です。一致すれば、モデルを使わずに実行します。
4. **LLM**: `chat_with_tools`（`pipeline/query/chat.py`）が、`pipeline/query/tools.py` のツールを渡してモデルに1回だけ問い合わせます。最初のツール呼び出しを、カードと同じように実行します。文章だけの返答はそのまま表示します。範囲外の質問には、対応できる質問を挙げて断るよう、システムプロンプトで指示しています。
5. **ログ**: `ask_query_log_enabled` がオンなら、`log_query` が `ask_query_log` に1行書きます。

### 追加の質問: `POST /api/{agency_id}/conversations/{cid}/followup`

`followup_endpoint` は、質問を `pipeline/query/followup.py: answer_followup` に渡します。前の結果だけから答え、ツールは実行しません。`context_message_id` は、呼び出し元自身の会話にあるアシスタントのメッセージでなければなりません。`GET /ask/followup-enabled` は、入力欄のために `{enabled, max_question_chars}` を返します。

### 集計を読むツール

どの経路も最後は `dispatch()` と `_tool_*` のハンドラーに行き着きます。ハンドラーが `agg_*` テーブルを読むか、ClickHouse の `updates` をスキャンするかは、ツールによって決まります。

- **ランキング系**は `top_n`、`on_time`、`trend` と、`dimension="dow"` の `compare_segments`、つまり `cmp_service` です。既定では `agg_*` を読み、時間帯で絞ると ClickHouse をライブでスキャンします。`on_time` は、集計が対応していない許容幅を指定したときもライブでスキャンします。中身は `pipeline/reports/rankings.py` のレポート関数で、`compute_ranking` や `compute_trend_series` などです。
- `route_stats`、`dimension="service_type"` の `compare_segments`、`segment_hotspots`、`schedule_realism_segments` には集計がありません。常に `updates` をスキャンします（`pipeline/query/tool_queries.py`）。
- `schedule_realism` は、到着を送ると確認できた事業者では `agg_route_segment_runtime` を読み、ほかの事業者では `schedule_realism_segments` のスキャンに戻ります。

### 利用ログ

`ask_query_log` は、答え1つにつき1行です。`ask_query_log_enabled` のスイッチに従います。

| `router_stage` | 書くもの | `question` |
|---|---|---|
| `rules`、`llm`、`no_history` | `POST /ask` | 質問の文 |
| `card_signed_in`、`card_signed_out` | カード | 空 |
| `followup` | 追加の質問。数値の検査の結果も書く | 空 |

- 調査ノートの行には、ユーザー ID、会話 ID、引数、文を入れません。
- 書き込みはリクエストのトランザクションに従い、自分の失敗は握りつぶします。そのため、ログのせいでカードが失敗したり、答えが消えたりはしません。
- 管理画面の Ask ops は、このテーブルから、直近 `DEFAULT_RANGE_DAYS` 日のツールごとの件数を示します。

## LLM を使える人

LLM に届くには、ログインしていて、管理者が `users.llm_approved` を立てた呼び出し元である必要があります。LLM を使う2つの入口は、別々の場所でこれを確かめます。

| 入口 | 確かめる場所 | 拒否された呼び出し元に返るもの |
| --- | --- | --- |
| `POST /conversations/{id}/followup` | ハンドラー内の `require_llm_approved(user)`（`api/security.py`） | `403 llm_not_approved` |
| `POST /ask` | `chat_with_tools` の `_call_llm`。ルーターが渡す `llm_approved` 引数で判定 | `200` と、承認されていないことを伝える答え |

- `/ask` は、リクエスト全体を最初に拒否できません。ルールはモデルなしで多くの質問に答え、それは誰にでも開いているからです。そのためフラグを `chat_with_tools` に渡し、モデルの呼び出しだけを止めます。プロバイダーに接続する前に `error_kind="not_approved"` を返します。
- 匿名の呼び出し元にはユーザーの行がないので、ルーターは `llm_approved=False` を渡します。使えるのはルールとカードだけです。
- 管理者は `PATCH /api/admin/users/{uid}` か `PATCH /api/admin/users/bulk` でフラグを切り替えます。どちらも、値が実際に変わったときに `login_events` へ `llm_approved_changed` の行を書きます。
- 予算の管理は承認だけです。承認された呼び出し元の呼び出しを制限するのは、すべてのルートに共通の1分あたりの制限（`api/middleware/ratelimit.py` の `DEFAULT_LIMIT`）だけです。1日あたりの上限はなく、設けるにはユーザーごとの計量の仕組みを新しく作る必要があります。

## キルスイッチと停止の条件

スイッチはすべて `pipeline/flags.py` を通して読みます。管理者が `feature_flags` に書いた値が、環境変数の既定値より優先します。

| フラグ | 既定 | オフのとき |
|---|---|---|
| `ask_llm_enabled` | オン | どこでもモデルを呼びません。`/ask` は無効だと答え、追加の質問も無効になります。 |
| `ask_followup_enabled` | オフ | 追加の質問の欄を隠し、`POST .../followup` は `503 followup_disabled` を返します。`.env.example` はオンにしています。 |
| `ask_router_enabled` | オン | `/ask` がルールを飛ばし、すべての質問が LLM の段へ進みます。 |
| `ask_history_enabled` | オン | `/ask` が履歴を無視します。履歴による振り分けも `no_history` の答えもありません。 |
| `ask_intent_cache_enabled` | オフ | LLM の段が意図キャッシュを読みません。カードは書き込みを続けます。 |
| `ask_query_log_enabled` | オン | `ask_query_log` に行を書きません。 |

追加の質問が有効になるのは、`ask_followup_enabled` と `ask_llm_enabled` がどちらもオンで、設定済みのプロバイダーを `ASK_FOLLOWUP_PROVIDERS` が許すときだけです（`followup.ais_enabled`）。503 は承認の確認より先に返すので、無効な機能が 403 を返すことはありません。

モデルに届かないとき、`/ask` は 200 と、原因ごとのメッセージを返します。

| `error_kind` | メッセージのキー | 原因 |
|---|---|---|
| `disabled` | `llm_disabled` | `ask_llm_enabled` がオフ。承認より先に確かめます。 |
| `not_approved` | `llm_not_approved` | 呼び出し元が承認されていない。 |
| `no_providers` | `llm_unconfigured` | プロバイダーのキーがないか、許可リストが許すものがない。 |
| `rate_limit` | `llm_rate_limited` | どこかの段が 429 を返し、どの段も答えなかった。 |
| それ以外 | `service_unreachable` | タイムアウト、接続やプロバイダーのエラー。 |

`/api/config` は、プロバイダーのキーがあり、かつ `ask_llm_enabled` がオンであることを `llm_enabled` として返します（`api/main.py`）。これが false なら入力欄を隠します。カード、スレッド、書き出しにキーは要りません。

モデルの呼び出しを止める条件は次のとおりです。

- `/ask` は1リクエストにつき1回だけ、温度0で問い合わせます。使うのは最初のツール呼び出しだけで、答えはモデルが書くのではなく、ツールの結果から組み立てます。
- 追加の質問は、ツールを渡さず温度0で1回だけ問い合わせます。モデルが見るのは前の結果と系統名だけで、表の行数は `MAX_CONTEXT_TABLE_ROWS` までです。空の質問、長すぎる質問、承認されていない呼び出し元は、呼び出しの前に返します。
- 数値の検査（`hallucination_guard.py`）は、結果にない数字を挙げた追加の質問の答えを `numeric_guard_fallback` に差し替えます。
- 各プロバイダーの待ち時間は30秒（`REQUEST_TIMEOUT`）で、SDK の再試行はありません。接続を拒否されたときだけ1回再試行し、それ以外の失敗では次の段へ移ります。
- 意図キャッシュが質問の文そのものに当たったときは、保存したツール呼び出しで答え、モデルは呼びません。そのため `ask_llm_enabled` がオフでも答えられます。

プロバイダー（`pipeline/query/llm_client.py`）:

- `CHAT_PROVIDERS` が段の順番を決めます。未設定なら `gemini` です。`.env.example` は `gemini,openai` で、有料の OpenAI を最後に置きます。
- `ASK_CHAT_ALLOWED_PROVIDERS` は `/ask` 用の厳格な許可リストで、既定では未設定です。
- `ASK_FOLLOWUP_PROVIDERS`（既定は `gemini,openai`）は、追加の質問について同じ役をします。空にすると、どのプロバイダーも許しません。

## コードの場所

- `frontend/src/tabs/AskTab.tsx`: 調査ノートの画面、スレッド、実行
- `frontend/src/components/askCardTemplates.ts`: カードのテンプレート
- `api/routers/ask.py` と `api/routers/conversations.py`: 自由文の経路、カード、スレッド、追加の質問
- `pipeline/query/tools.py`: ツールの仕様、`dispatch`、`render_tool_result`、`_LOCALES` のサーバー側の文言
- `pipeline/query/chat.py`、`llm_client.py`、`followup.py`: LLM の段、プロバイダーの段、追加の質問
- `pipeline/query/router.py`: ルールと履歴の判定

クライアントの文言は `ask.*` にあります。`_LOCALES` はツールが出すすべての文言を両方の言語で持ち、`tests/query/test_tools_locale.py` が値をそのまま固定します。追加の質問のシステムプロンプトは `followup.py` にあります。

## 確認方法

- ルールと LLM の段: `tests/query/` の `test_router.py`、`test_chat_intent_cache.py`、`test_chat_error_leakage.py`、`test_llm_client.py`
- エンドポイント: `tests/api/test_api_ask.py`（ルール、履歴による振り分け、ログ、CSRF）と `tests/api/test_conversations.py`（カード、追加の質問とそのスイッチ）
- ほとんどは使い捨ての Postgres と ClickHouse が必要です。ClickHouse のテストは、`RUN_CH_INTEGRATION=1` がないと黙ってスキップします（`transit-app-gotchas`）。

手で確かめるときは、自分のデータベースに向けて行います（`AGENTS.md` ▸ Hard rules）。

1. LLM の段を試すには `.env` に `GEMINI_API_KEY` を設定します。キーがなくても API は起動します。データを読み込んだ状態で `make serve` を動かし、調査ノートでカードを実行します。モデルは使いません。
2. 承認されたユーザーで追加の質問を送ります。`ASK_FOLLOWUP_ENABLED=false` にすると入力欄が消え、`POST .../followup` は 503 を返します。
3. `/ask` を直接呼んで、ルールの答えを確かめます。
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
   `router_stage: "rules"` が返るはずです。どのルールにも当たらない質問は `"llm"` を返し、`ASK_LLM_ENABLED=false` のもとでは無効だという答えを返します。
