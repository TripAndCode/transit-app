# 調査ノート（Ask タブ）

[English](ask-tab.md) | 日本語

調査ノートは、1つの事業者の遅延データについて、用意済みの分析をカードから実行し、調査として残す画面です。自由な質問に答える画面ではありません。自由文が LLM に届くのは、追加の質問の欄と `/ask` API だけで、どちらもキルスイッチと管理者の承認を通ります。コードでは `ask` の名前を使います。短い説明は `docs/architecture.md` ▸ "Notebook and the LLM" にあります。

## 画面

`/agencies/:agencyId/ask` は、最初に開く画面ではありません。レールの「調査ノート」のリンク、コマンドパレット、`g q` のキー操作、スマートフォンの「その他」シートから開きます。質問を入力する欄はなく、左にカード、右に「あなたの調査」が並びます。1行で、分析を実行する条件を示します。条件を変えられるのはスコープバーだけです。

| 区分 | カード | 必要なもの |
|---|---|---|
| すぐ実行 | `top_delay`、`ontime_rank` | なし |
| 1系統の分析 | `stop_patterns`、`stop_hotspots`、`route_trend`、`weekday_vs_weekend`、`route_overview` | 共通の選択欄で選ぶ路線 |

- どのカードも、日と時刻表をスコープバーから取ります。例外は「平日 vs 土日祝」で、自分で日を分けます。
- 答えには、質問、条件、書き出しメニュー（PNG、CSV、手順の JSON）、根拠の1行を表示します。折りたたみの欄に、答えごとの経路（SQL か AI か）、`DefinitionMeta`、ツール、引数、結果を収めます。次の一手のチップは、その答えを出したときの条件で分析をやり直し、チップが変えた点だけが違います。
- 答えは、同じ数値を表示する画面へのリンクで終わります（`frontend/src/tabs/ask/cardHome.ts`）。リンクには、メッセージの `conditions` にあるスコープを付けます。期間を記録していない保存済みのカードには、リンクがありません。
- スコープバーは、スレッドの `filter_ctx`（期間、日、時刻表、時間帯、路線）を編集します。スレッドは、停留所、方向、許容、早発の条件を保存しません。ログインしていない読者のスレッドは localStorage にあり、ログイン時にサーバーへ移ります。
- 追加の質問の欄が、自由文を入力できる唯一の場所です。追加の質問が有効で、ログイン中の呼び出し元が承認済みのときだけ表示します。

## リクエストの経路

### カード: モデルを使わない

カードは `tool` と `args` を持つので、ルールも LLM も通らず、`pipeline.query.tools.dispatch` へ直接進みます。

- **ログイン中:** `POST /api/{agency_id}/conversations`、続けて `.../conversations/{cid}/messages` です。答えは調査に保存されます。
- **ログインなし:** `POST /api/{agency_id}/ask/card` が同じ `_run_card` を実行します。何も保存せず、ブラウザが保持するメッセージを返します。

数値をレポートも計算するカードは、そのレポートの `DefinitionMeta`（`pipeline.reports.report_stamp.report_definition`）を持ちます。`top_n`、`on_time`、`trend`、`cmp_service` です。ほかのツールは持ちません。

### 自由文: `POST /api/{agency_id}/ask`

`api/routers/ask.py: ask()` は、答えられた最初の手順で止まります。

1. **検査。** `csrf_guard` と共通のレート制限です。空の質問は 400、質問は500文字までで、履歴は直近3ターンだけ使います。
2. **履歴の振り分け**（`ask_history_enabled` がオンの間）。追従の言い回し（`is_follow_up`）や、路線を示さない参照（`needs_history`）は、そのまま LLM へ送ります。履歴がなければ、`needs_previous_turn` が `no_history` で答えます。
3. **ルール**（`ask_router_enabled` がオンの間）。`match_rules`（`pipeline/query/router.py`）が既知の言い回しをツールに対応づけ、モデルなしで実行します。
4. **LLM。** `chat_with_tools`（`pipeline/query/chat.py`）が、`pipeline/query/tools.py` のツールを渡してモデルに1回尋ね、最初のツール呼び出しをカードと同じように実行します。
5. **ログ。** `ask_query_log_enabled` がオンの間、`ask_query_log` に1行書きます。行にはステージが入り、ユーザー ID は入りません。

### 追加の質問: `POST /api/{agency_id}/conversations/{cid}/followup`

`answer_followup`（`pipeline/query/followup.py`）は、前の結果だけから答え、ツールは実行しません。`context_message_id` は、呼び出し元自身の会話にあるアシスタントのメッセージでなければなりません。

ランキング系のツールは標準で `agg_*` を読み、時間帯を指定したときは ClickHouse を直接走査します。`route_stats`、`segment_hotspots`、`service_type` の比較は常に走査します（`pipeline/query/tool_queries.py`）。

## LLM の関門

**承認。** モデルに届くのは、管理者が `users.llm_approved` を設定した、ログイン中の呼び出し元だけです（`PATCH /api/admin/users/{uid}` または `/bulk`）。

| 入口 | 関門 | 断られた呼び出し元に見えるもの |
|---|---|---|
| 追加の質問 | ハンドラーの `require_llm_approved` | `403 llm_not_approved` |
| `/ask` | `chat_with_tools`（ルーターの `llm_approved` から） | 「承認されていません」という `200` の答え |

ルールはモデルなしで多くの質問に答えるので、`/ask` は最初にリクエスト全体を断れません。ログインしていない呼び出し元は、ルールとカードだけを使えます。予算の管理は承認だけで、共通の1分あたりの制限のほかに、1日の上限はありません。

**キルスイッチ**は `pipeline/flags.py` から読みます。

| フラグ | 既定 | オフのとき |
|---|---|---|
| `ask_llm_enabled` | オン | どこでもモデルを呼ばず、`/ask` は無効と答えます。 |
| `ask_followup_enabled` | オフ | 欄が隠れ、エンドポイントは承認の検査より先に `503 followup_disabled` を返します。 |
| `ask_router_enabled` | オン | `/ask` はルールを通りません。 |
| `ask_history_enabled` | オン | 履歴の振り分けも `no_history` もなくなります。 |
| `ask_intent_cache_enabled` | オフ | LLM の段はインテントキャッシュを使いません。キャッシュの一致はモデルを必要としません。 |
| `ask_query_log_enabled` | オン | ログの行を書きません。 |

追加の質問には、`ASK_FOLLOWUP_PROVIDERS` が設定済みのプロバイダーを許可していることも必要です。

モデルに届かないとき、`/ask` は `error_kind` に応じたメッセージを `200` で返します。`disabled`、`not_approved`、`no_providers`（キーがない、または許可リストが認めるものがない）、`rate_limit`、それ以外は `service_unreachable` です。

**1回の呼び出しの上限。**

- `/ask` は、温度0で1回だけ補完を送り、最初のツール呼び出しだけを使い、答えはツールの結果から作ります。
- 追加の質問は、ツールなしで1回だけ補完を送ります。見えるのは前の結果だけで、表の行は `MAX_CONTEXT_TABLE_ROWS` までです。数値ガード（`hallucination_guard.py`）は、結果にない数値を引用した答えを置き換えます。
- プロバイダーごとの待ち時間は30秒です。接続を拒否されたときは1回再試行し、ほかの失敗は次のプロバイダーへ移ります。
- `CHAT_PROVIDERS` がプロバイダーの順を決めます。`ASK_CHAT_ALLOWED_PROVIDERS` は `/ask` の、`ASK_FOLLOWUP_PROVIDERS` は追加の質問の、厳格な許可リストです。

## コードの場所

- `frontend/src/tabs/AskTab.tsx`。
- `api/routers/ask.py` と `conversations.py`: 自由文、カード、スレッド、追加の質問。
- `pipeline/query/`: `tools.py`（ツールの定義、`dispatch`、`_LOCALES` のサーバー文言。`tests/query/test_tools_locale.py` が固定）、`router.py`、`chat.py`、`llm_client.py`、`followup.py`。

## 確認方法

`tests/query/` と `tests/api/test_api_ask.py`、`test_conversations.py` です。手で確かめるときは、自分の DB を使います（`AGENTS.md` の「Hard rules」）。`/ask` に「遅延ワースト10」を送ると、`router_stage: "rules"` が返ります。
