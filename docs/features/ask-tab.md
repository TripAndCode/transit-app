# Notebook (the Ask tab)

English | [日本語](ask-tab.ja.md)

The notebook (調査ノート) runs ready-made analyses of one agency's delay data from
cards, and keeps them as investigations. Free text reaches an LLM only through the
follow-up box and the `/ask` API, behind kill switches and an admin's approval. Read
this before changing a card, the follow-up, the LLM path or its gates.

User copy says "notebook". Routes, endpoints, components, i18n keys (`ask.*`) and
tables keep the `ask` name. `docs/architecture.md` ▸ "Notebook and the LLM" has the
short version.

## The screen

`/agencies/:agencyId/ask` is not a landing tab. Readers reach it from the rail's
Notebook link below the seven destinations, from the command palette, with the
`g q` chord, or from the More sheet on a phone.

There is no box to type a question into. The landing shows the cards on the left and
"Your investigations" on the right. One line under the header states the conditions
an analysis will run under; the scope bar is the only place to change them.

| Section | Cards | Needs |
|---|---|---|
| Run at once | Top-N delays (`top_delay`), On-time rate ranking (`ontime_rank`) | nothing |
| Analyses for one route | `stop_patterns`, `stop_hotspots`, `route_trend`, `weekday_vs_weekend`, `route_overview` | a route from the shared picker |

- **Route picker.** When the scope names routes, the picker offers only those, and a
  one-route scope runs without a pick. Some route tools intersect the pick with the
  scope's routes and others replace them, so a route outside the scope would make
  the analyses disagree.
- **Days.** Every card takes its days and timetable from the scope bar. The one
  exception is Weekday vs Weekend/Holiday, which splits the days itself
  (`_day_type_ctx` in `pipeline/reports/rankings.py`).
- **Result.** The step's question as the heading, the conditions it ran under as
  tags, and an Export menu. One line under the summary states the basis: the
  observations, what the values are, what counts as on time, which readings were
  dropped, how repeated polls of one stop event count, and the method stamp.
- **Next steps.** Chips under an answer ask the same analysis again under the
  conditions that answer ran under, not the thread's current ones. So the new answer
  differs only by the chip's change. "Compare with the period before" steps back by
  the period's length rounded up to whole weeks, so the two periods never overlap
  and cover the same weekdays.
- **Provenance.** A folded section holds the investigation's steps and, per answer,
  its path (SQL or AI), `DefinitionMeta`, and the recorded tool, arguments and result.
- **Exports.** A chart PNG, a CSV per table and the step as JSON, each recording the
  filters the answer ran under. The CSV's key/value preamble ends with the agency's
  open-data credit (`data_source`).

### Link to the question's home

Every card's figure is one a screen also shows, so each answer ends with a link to
that screen (`frontend/src/tabs/ask/cardHome.ts`):

- ranking, on-time and weekday/weekend cards open Routes or Compare;
- a trend card opens the daily trend on Time;
- a route overview opens its route's page, and a stop-pattern or hotspot card that
  page's stop bars (`sub_tab=stops`).

The link carries the scope the card was answered under:

- The period, routes, days, time band and service come from the message's
  `conditions`, which `_run_card` records at dispatch. A card's own dates and route
  win over them.
- A saved card whose message recorded no period has no link, because the screen's
  default days would show other figures.
- Ranking links set `sparse=1`, so Routes ranks at `MIN_GROUP_SAMPLES`, the floor
  every ranking card applies. A ranking card over named routes also sets `retired=1`
  and `zero_delay=1`, since it lists those routes.
- An on-time card's `threshold_min` becomes the scope's late tolerance, with every
  early departure on time, as the tool counts it.
- Time's trend is daily, so a weekly or monthly trend card's link says "daily".
- One route split by day type (`compare_segments`, `dimension="service_type"`) has
  no home and no link.

### Conditions and saving

- The scope bar edits the open thread's `filter_ctx`: period, days, timetable, time
  band and routes. A thread stores no stop, direction, tolerance or early-departure
  condition, so those are not used and show greyed once changed.
- Each edit is saved as it is made. One saver per thread
  (`frontend/src/api/threadFilterSaver.ts`) turns a burst of edits into at most two
  PATCHes, in order, ending with the latest. A card waits until those saves land.
- A signed-out reader's threads live in localStorage
  (`frontend/src/api/conversationsAnon.ts`) and move to the server at sign-in.

### Follow-up box

The only free-text input. It shows only when the follow-up is enabled (see Kill
switches) and the signed-in caller is approved. It is grounded on the selected stop,
or else on the latest answer with a tool result.

## Request paths

### Cards: no model

A card names its `tool` and `args`, so it skips the rules and the LLM and goes
straight to `pipeline.query.tools.dispatch`.

- **Signed in:** `POST /api/{agency_id}/conversations`, then
  `POST /api/{agency_id}/conversations/{cid}/messages`
  (`append_message_endpoint`). The answer is saved in the investigation. A request
  that names a `chip_id` gets 410.
- **Signed out:** `POST /api/{agency_id}/ask/card` runs the same `_run_card`, stores
  nothing, and returns the message for the browser to keep.
- A signed-in card also upserts its summary into `ask_intent_cache` as
  `last_question`, in a savepoint, whatever `ask_intent_cache_enabled` says. The flag
  gates the LLM stage's cache reads, not this write.

A card whose figures a report also computes carries that report's `DefinitionMeta`
(`pipeline.reports.report_stamp.report_definition`):

| Card tool | Stamp it carries |
|---|---|
| `top_n` by `avg_delay` / `on_time_rate` / `worst_5min` | `ranking` / `on_time` / `worst_5min` |
| `on_time` | `on_time`, with `threshold_min` as the window "up to N min late" |
| `trend` | `trend` as exported: the daily series alone |
| `cmp_service` (`compare_segments`, `dimension="dow"`) | `compare_ranking` |

Every other tool computes figures no report does, and carries no stamp.

### Free text: `POST /api/{agency_id}/ask`

`api/routers/ask.py: ask()` takes one question and stops at the first step that
answers it:

1. **Checks.** `csrf_guard` and the shared rate limit run first. An empty question
   gets 400, and a question is at most 500 characters. Only the last 3 turns of
   history are used.
2. **History routing**, while `ask_history_enabled` is on.
   - With history, a follow-up phrase (`is_follow_up`, such as もっと) or a question
     that points back without naming a route (`needs_history`, such as その路線は？)
     goes straight to the LLM.
   - With no history, `needs_previous_turn` answers stage `no_history` for a question
     a first turn cannot answer, such as さっき or 同じ条件.
3. **Rules**, while `ask_router_enabled` is on. `match_rules` (`_RULES` in
   `pipeline/query/router.py`) maps a known phrasing to a tool, such as
   遅延.*ワースト to `top_n`. A match dispatches with no model.
4. **LLM.** `chat_with_tools` (`pipeline/query/chat.py`) asks the model once, with
   the tools from `pipeline/query/tools.py`. Its first tool call is dispatched like a
   card. A plain-text reply is shown as written; the system prompt asks the model to
   decline out-of-scope questions and suggest supported ones.
5. **Log.** One `ask_query_log` row through `log_query`, while
   `ask_query_log_enabled` is on.

### Follow-up: `POST /api/{agency_id}/conversations/{cid}/followup`

`followup_endpoint` hands the question to `pipeline/query/followup.py:
answer_followup`. It answers only from the earlier result and never runs a tool.
`context_message_id` must name an assistant message in the caller's own
conversation. `GET /ask/followup-enabled` returns `{enabled, max_question_chars}`
for the box.

### Which tools read aggregates

Every path ends in `dispatch()` and a `_tool_*` handler. Whether that handler reads
`agg_*` tables or scans `updates` in ClickHouse depends on the tool:

- **The ranking family**, `top_n`, `on_time`, `trend` and `compare_segments` with
  `dimension="dow"` (`cmp_service`), reads `agg_*` by default. It scans ClickHouse
  live for a time-band request, and `on_time` also does for a threshold the
  aggregates don't cover. These are the report functions in
  `pipeline/reports/rankings.py`, such as `compute_ranking` and
  `compute_trend_series`.
- `route_stats`, `compare_segments` with `dimension="service_type"`,
  `segment_hotspots` and `schedule_realism_segments` have no aggregate. They always
  scan `updates` (`pipeline/query/tool_queries.py`).
- `schedule_realism` reads `agg_route_segment_runtime` for an agency confirmed to send
  arrivals, and falls back to the `schedule_realism_segments` scan for the rest.

### Usage log

`ask_query_log` holds one row per answer, on the `ask_query_log_enabled` switch.

| `router_stage` | Written by | `question` |
|---|---|---|
| `rules`, `llm`, `no_history` | `POST /ask` | the question text |
| `card_signed_in`, `card_signed_out` | a card | empty |
| `followup` | a follow-up, with the numeric-guard verdict | empty |

- Notebook rows carry no user id, conversation id, arguments or text.
- The write follows the request's transaction and swallows its own failure, so
  logging never fails a card or loses an answer.
- The admin Ask ops page reports per-tool counts from it over the trailing
  `DEFAULT_RANGE_DAYS` days.

## Who may reach the LLM

Reaching an LLM requires a signed-in caller whose `users.llm_approved` an admin has
set. The two LLM surfaces enforce it in different places:

| Surface | Where the gate runs | Rejected caller sees |
| --- | --- | --- |
| `POST /conversations/{id}/followup` | `require_llm_approved(user)` in the handler (`api/security.py`) | `403 llm_not_approved` |
| `POST /ask` | `_call_llm` in `chat_with_tools`, from the `llm_approved` argument the router passes | `200` with an honest "not approved" answer |

- `/ask` cannot reject the whole request up front, because the rules answer many
  questions with no model, and those stay open to every caller. So the flag goes
  into `chat_with_tools` and stops only the model call, returning
  `error_kind="not_approved"` before any provider is contacted.
- Anonymous callers have no user row, so the router passes `llm_approved=False`.
  They get the rules and cards, nothing more.
- Admins set the flag through `PATCH /api/admin/users/{uid}` or
  `PATCH /api/admin/users/bulk`. Each writes an `llm_approved_changed` row to
  `login_events` when the value actually changes.
- Approval is the whole budget control. An approved caller's calls are bounded only
  by the per-minute limiter every route shares (`DEFAULT_LIMIT` in
  `api/middleware/ratelimit.py`). There is no daily allowance, and adding one means
  building a per-user meter.

## Kill switches and stopping rules

Every switch is read through `pipeline/flags.py`. An admin override in
`feature_flags` wins over the environment default.

| Flag | Default | When off |
|---|---|---|
| `ask_llm_enabled` | on | No model call anywhere. `/ask` answers as disabled, and the follow-up is disabled. |
| `ask_followup_enabled` | off | The follow-up box hides, and `POST .../followup` returns `503 followup_disabled`. `.env.example` turns it on. |
| `ask_router_enabled` | on | `/ask` skips the rules, and every question reaches the LLM stage. |
| `ask_history_enabled` | on | `/ask` ignores history: no follow-up routing and no `no_history` answer. |
| `ask_intent_cache_enabled` | off | The LLM stage does not read the intent cache. Cards still write it. |
| `ask_query_log_enabled` | on | No `ask_query_log` rows. |

The follow-up is enabled only when `ask_followup_enabled` and `ask_llm_enabled` are
both on and `ASK_FOLLOWUP_PROVIDERS` allows a configured provider
(`followup.ais_enabled`). The 503 comes before the approval check, so a disabled
feature never answers 403.

When the model cannot be reached, `/ask` answers 200 with a message for the cause:

| `error_kind` | Message key | Cause |
|---|---|---|
| `disabled` | `llm_disabled` | `ask_llm_enabled` is off. Checked before approval. |
| `not_approved` | `llm_not_approved` | The caller is not approved. |
| `no_providers` | `llm_unconfigured` | No provider key, or none the allowlist permits. |
| `rate_limit` | `llm_rate_limited` | A rung answered 429 and none answered. |
| anything else | `service_unreachable` | Timeouts, connection or provider errors. |

`/api/config` reports `llm_enabled` as a provider key and `ask_llm_enabled` together
(`api/main.py`), and the box hides when it is false. Cards, threads and exports need
no key.

What bounds each model call:

- `/ask` sends one completion per request, at temperature 0. Only the first tool call
  is used, and the answer is rendered from the tool result, not written by the
  model.
- The follow-up sends one completion with no tools, at temperature 0. It sees only
  the earlier result and route labels, with table rows capped at
  `MAX_CONTEXT_TABLE_ROWS`. An empty, too-long or unapproved question returns
  before any call.
- The numeric guard (`hallucination_guard.py`) replaces a follow-up answer that
  quotes a number the result does not hold with `numeric_guard_fallback`.
- Each provider gets 30 seconds (`REQUEST_TIMEOUT`) and no SDK retries. A refused
  connection is retried once; any other failure moves to the next rung.
- The intent cache's exact-text hit answers from a stored tool call without calling
  a model, so it can answer while `ask_llm_enabled` is off.

Providers (`pipeline/query/llm_client.py`):

- `CHAT_PROVIDERS` orders the ladder. It is `gemini` when unset; `.env.example` ships
  `gemini,openai`, with OpenAI as the paid rung last.
- `ASK_CHAT_ALLOWED_PROVIDERS`, unset by default, is a hard allowlist for `/ask`.
- `ASK_FOLLOWUP_PROVIDERS` (default `gemini,openai`) does the same for the
  follow-up; an empty value allows none.

## Where the code lives

- `frontend/src/tabs/AskTab.tsx`: the notebook screen, threads and dispatch.
- `frontend/src/components/askCardTemplates.ts`: the card templates.
- `api/routers/ask.py` and `api/routers/conversations.py`: the free-text path, cards,
  threads and the follow-up.
- `pipeline/query/tools.py`: tool specs, `dispatch`, `render_tool_result` and the
  server strings in `_LOCALES`.
- `pipeline/query/chat.py`, `llm_client.py` and `followup.py`: the LLM stage, the
  provider ladder and the follow-up.
- `pipeline/query/router.py`: the rules and the history checks.

Client strings live under `ask.*`. `_LOCALES` holds every string a tool can emit, in
both languages, and `tests/query/test_tools_locale.py` pins them exactly. The
follow-up's system prompts are in `followup.py`.

## How to verify

- Rules and LLM stage: `tests/query/test_router.py`, `test_chat_intent_cache.py`,
  `test_chat_error_leakage.py` and `test_llm_client.py` under `tests/query/`.
- Endpoints: `tests/api/test_api_ask.py` (rules, history routing, logging, CSRF) and
  `tests/api/test_conversations.py` (cards, the follow-up and its switches).
- Most need the throwaway Postgres and ClickHouse, and the ClickHouse tests skip
  silently without `RUN_CH_INTEGRATION=1` (`transit-app-gotchas`).

By hand, against a database you own (`AGENTS.md` ▸ Hard rules):

1. Set `GEMINI_API_KEY` in `.env` for the LLM steps; the API boots without one. Run
   `make serve` with data loaded, open the notebook and run a card. No model is used.
2. As an approved user, send a follow-up. With `ASK_FOLLOWUP_ENABLED=false` the box
   hides, and `POST .../followup` returns 503.
3. Call `/ask` directly to see the rules answer:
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
   Expect `router_stage: "rules"`. A question no rule knows returns `"llm"`, or the
   disabled answer under `ASK_LLM_ENABLED=false`.
