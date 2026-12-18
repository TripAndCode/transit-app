# Notebook (the Ask tab)

English | [日本語](ask-tab.ja.md)

The notebook (調査ノート) runs ready-made analyses of one agency's delay data from
cards and keeps them as investigations. It is not a free-text Q&A. Free text reaches
an LLM only through the follow-up box and the `/ask` API, behind kill switches and an
admin's approval. Code keeps the `ask` name. `docs/architecture.md` ▸ "Notebook and the
LLM" has the short version.

## The screen

`/agencies/:agencyId/ask` is not a landing tab. It opens from the rail's Notebook
link, the command palette, the `g q` chord, or the phone's More sheet. There is no
box to type a question into: the cards sit on the left and "Your investigations" on
the right. One line states the conditions an analysis runs under; the scope bar is
the only place to change them.

| Section | Cards | Needs |
|---|---|---|
| Run at once | `top_delay`, `ontime_rank` | nothing |
| Analyses for one route | `stop_patterns`, `stop_hotspots`, `route_trend`, `weekday_vs_weekend`, `route_overview` | a route from the shared picker |

- Every card takes its days and timetable from the scope bar, except Weekday vs
  Weekend/Holiday, which splits the days itself.
- An answer shows the question, its conditions, an Export menu (PNG, CSV, step JSON)
  and one basis line. A folded section holds each answer's path (SQL or AI),
  `DefinitionMeta`, tool, arguments and result. Next-step chips rerun the analysis
  under the conditions the answer ran under, changing only the chip's part.
- Every answer links to the screen that shows the same figure
  (`frontend/src/tabs/ask/cardHome.ts`), carrying the scope from the message's
  `conditions`. A saved card with no recorded period has no link.
- The scope bar edits the thread's `filter_ctx` (period, days, timetable, time band,
  routes). A thread stores no stop, direction, tolerance or early-departure
  condition. A signed-out reader's threads live in localStorage and move to the
  server at sign-in.
- The follow-up box is the only free-text input. It shows only when the follow-up is
  enabled and the signed-in caller is approved.

## Request paths

### Cards: no model

A card names its `tool` and `args`, so it skips the rules and the LLM and goes to
`pipeline.query.tools.dispatch`.

- **Signed in:** `POST /api/{agency_id}/conversations`, then `.../conversations/{cid}/messages`.
  The answer is saved in the investigation.
- **Signed out:** `POST /api/{agency_id}/ask/card` runs the same `_run_card`, stores
  nothing and returns the message for the browser to keep.

A card whose figures a report also computes carries that report's `DefinitionMeta`
(`pipeline.reports.report_stamp.report_definition`): `top_n`, `on_time`, `trend`
and `cmp_service`. Other tools carry none.

### Free text: `POST /api/{agency_id}/ask`

`api/routers/ask.py: ask()` stops at the first step that answers:

1. **Checks.** `csrf_guard` and the shared rate limit. An empty question gets 400; a
   question is at most 500 characters; the last 3 turns of history are used.
2. **History routing,** while `ask_history_enabled` is on. A follow-up phrase
   (`is_follow_up`) or a back-reference without a route (`needs_history`) goes
   straight to the LLM. With no history, `needs_previous_turn` answers `no_history`.
3. **Rules,** while `ask_router_enabled` is on. `match_rules` (`pipeline/query/router.py`)
   maps a known phrasing to a tool and dispatches with no model.
4. **LLM.** `chat_with_tools` (`pipeline/query/chat.py`) asks the model once with the
   tools from `pipeline/query/tools.py` and dispatches its first tool call like a
   card.
5. **Log.** One `ask_query_log` row, while `ask_query_log_enabled` is on. Rows
   carry the stage and no user id.

### Follow-up: `POST /api/{agency_id}/conversations/{cid}/followup`

`answer_followup` (`pipeline/query/followup.py`) answers only from the earlier result
and never runs a tool. `context_message_id` must name an assistant message in the
caller's own conversation.

The ranking tools read `agg_*` by default and scan ClickHouse live for a time band;
`route_stats`, `segment_hotspots` and the `service_type` comparison always scan
(`pipeline/query/tool_queries.py`).

## The LLM's gates

**Approval.** Reaching a model needs a signed-in caller whose `users.llm_approved`
an admin has set (`PATCH /api/admin/users/{uid}` or `/bulk`).

| Surface | Gate | Rejected caller sees |
|---|---|---|
| follow-up | `require_llm_approved` in the handler | `403 llm_not_approved` |
| `/ask` | `chat_with_tools`, from the router's `llm_approved` | `200` with a "not approved" answer |

`/ask` cannot reject up front, because rules answer many questions with no model.
Anonymous callers get rules and cards only. Approval is the whole budget control,
beside the shared per-minute limiter; there is no daily allowance.

**Kill switches,** read through `pipeline/flags.py`:

| Flag | Default | When off |
|---|---|---|
| `ask_llm_enabled` | on | No model call anywhere; `/ask` answers as disabled. |
| `ask_followup_enabled` | off | The box hides; the endpoint returns `503 followup_disabled`, before the approval check. |
| `ask_router_enabled` | on | `/ask` skips the rules. |
| `ask_history_enabled` | on | No history routing and no `no_history`. |
| `ask_intent_cache_enabled` | off | The LLM stage skips the intent cache, whose hits need no model. |
| `ask_query_log_enabled` | on | No log rows. |

The follow-up also needs `ASK_FOLLOWUP_PROVIDERS` to allow a configured provider.

When the model cannot be reached, `/ask` answers 200 with a message for the
`error_kind`: `disabled`, `not_approved`, `no_providers` (no key, or none the
allowlist permits), `rate_limit`, or `service_unreachable` for anything else.

**Bounds on each call.**

- `/ask` sends one completion at temperature 0, uses only the first tool call, and
  renders the answer from the tool result.
- The follow-up sends one completion with no tools, seeing only the earlier result
  with table rows capped at `MAX_CONTEXT_TABLE_ROWS`. The numeric guard
  (`hallucination_guard.py`) replaces an answer that quotes a number the result lacks.
- Each provider gets 30 seconds; a refused connection is retried once, and any other
  failure moves to the next provider.
- `CHAT_PROVIDERS` orders the provider ladder. `ASK_CHAT_ALLOWED_PROVIDERS` is a hard
  allowlist for `/ask`, and `ASK_FOLLOWUP_PROVIDERS` for the follow-up.

## Where the code lives

- `frontend/src/tabs/AskTab.tsx`.
- `api/routers/ask.py` and `conversations.py`: free text, cards, threads, follow-up.
- `pipeline/query/`: `tools.py` (specs, `dispatch`, server strings in `_LOCALES`,
  pinned by `tests/query/test_tools_locale.py`), `router.py`, `chat.py`,
  `llm_client.py`, `followup.py`.

## How to verify

`tests/query/` and `tests/api/test_api_ask.py`, `test_conversations.py`. By hand, use a database you
own (`AGENTS.md` ▸ Hard rules); `/ask` with "遅延ワースト10" should return
`router_stage: "rules"`.
