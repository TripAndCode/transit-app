"""LLM tool-use surface for the Ask tab (v2).

Replaces the v1 single-intent classifier. The LLM now picks one of several
generic tools, each scoped to the request's :class:`~api.range.RangeCtx`.
Anything outside the tool surface (weather, fares, accidents) prompts the
model to refuse naturally and suggest 2–3 supported alternatives instead
of falling off the cliff with ``unknown: true``.

Public surface:

* :data:`TOOLS` — OpenAI-style function specs to pass as ``tools=`` on the
  chat-completions call.
* :func:`dispatch` — execute a tool call against Postgres (and, for the
  handful of handlers that read the live ``updates`` table, ClickHouse) and
  return a :class:`ToolResult`.
* :func:`render_tool_result` — produce a locale-appropriate summary
  string the frontend can show in the assistant bubble.

Localisation
------------
Every user-facing string is keyed on ``(template, locale)`` via
:data:`_LOCALES`. Handlers thread ``locale`` (``"ja"`` or ``"en"``) from
the middleware-driven request state into :func:`_summary`, so the same
data path renders in whichever language the UI is set to. The wire
contract column codes (``route_code``, ``service_type`` …) stay English
because the frontend i18n layer translates display names client-side.
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import clickhouse_connect

from api.range import (
    TIME_BAND_RANGES,
    RangeCtx,
    ServiceType,
    clamp_range_ctx,
    hour_param,
    last_closed_jst_day,
    resolve_service_dates,
)
from pipeline import perf, retained_reads
from pipeline.agg_sql import SEGMENT_HOLD_ALLOWANCE_SEC
from pipeline.query.labels import dow_label
from pipeline.query.results import ToolResult
from pipeline.query.stop_patterns import COLUMNS as PATTERN_COLUMNS
from pipeline.query.stop_patterns import PatternWindowTooLarge, query_stop_patterns
from pipeline.query.tool_queries import (
    route_compare_service,
    route_dow_breakdown,
    route_hour_dow_pattern,
    route_info,
    route_trend_shift,
    schedule_realism_segments,
    segment_hotspots,
)
from pipeline.reports import (
    compute_compare_ranking,
    compute_on_time,
    compute_ranking,
    compute_trend_series,
    compute_worst_5min,
)
from pipeline.reports.definition import DefinitionMeta
from pipeline.reports.rankings import (
    MIN_GROUP_SAMPLES,
    _round2,
    _weighted_avg_min,
    on_time_window,
    threshold_aggregates_serve,
)
from pipeline.reports.report_stamp import report_definition
from pipeline.reports.savepoint import savepoint
from pipeline.reports.segment_runtime import compute_segment_runtime
from pipeline.retained_reads import RangeNotRetained
from pipeline.route_catalog import left_out_unless_named, route_list, rows_to_fetch
from pipeline.stats import annotate_on_time_pct_confidence

_log = logging.getLogger(__name__)

_JST = ZoneInfo("Asia/Tokyo")


# Localisation table


# Keyed by (template_name, locale). Values are ``str.format``-style
# templates so handlers can interpolate route codes, counts, etc. without
# string-concatenation noise. Add a new template here rather than peppering
# inline ``if locale == "en"`` conditionals through the handlers.
_LOCALES: dict[tuple[str, str], str] = {
    ("stop_patterns", "ja"): "系統{route}：観測便を現在の時刻表に照合した経路別全停留所。未観測の経路は含みません。",
    ("stop_patterns", "en"): "Route {route}: complete current-schedule stop lists for observed patterns only.",
    ("stop_patterns_empty", "ja"): "照合できる経路がありません。期間・系統または時刻表との対応を確認してください。",
    ("stop_patterns_empty", "en"): "No matching pattern. Check the period, route scope and schedule mapping.",
    ("stop_patterns_large", "ja"): "対象が多いため期間を狭めてください。全停留所を保つため一部だけの表示は行いません。",
    ("stop_patterns_large", "en"): "Narrow the period. The complete stop list exceeds the limit and was not truncated.",
    ("route_arg_required", "ja"): "route 引数が必要です。",
    ("route_arg_required", "en"): "The route argument is required.",
    ("route_not_registered", "ja"): (
        "'{route}' は登録されている系統コードではありません。/api/{agency_id}/routes で一覧を確認してください。"
    ),
    ("route_not_registered", "en"): (
        "'{route}' is not a registered route code. See /api/{agency_id}/routes for the full list."
    ),
    ("route_no_data", "ja"): (
        "系統{route} の集計データが選択期間 ({from_date}〜{to_date}) にありません。"
        "期間を広げるか、フィルタを解除して試してください。"
    ),
    ("route_no_data", "en"): (
        "No aggregated data for route {route} in the selected window "
        "({from_date} to {to_date}). Try widening the range or clearing filters."
    ),
    ("route_summary", "ja"): "系統{route} の遅延サマリ",
    ("route_summary", "en"): "Delay summary for route {route}",
    ("unknown_metric", "ja"): "未知の metric: {metric}",
    ("unknown_metric", "en"): "Unknown metric: {metric}",
    ("no_data", "ja"): "データがありません。",
    ("no_data", "en"): "No data available.",
    ("ranking_summary", "ja"): "{label}ランキング 上位{count}系統",
    ("ranking_summary", "en"): "{label} ranking, top {count} routes",
    ("ranking_summary_worst", "ja"): "{label}ランキング 下位{count}系統",
    ("ranking_summary_worst", "en"): "{label} ranking, bottom {count} routes",
    ("label_ranking_ontime", "ja"): "定時運行",
    ("label_ranking_ontime", "en"): "On-time",
    ("label_ranking_delay", "ja"): "遅延",
    ("label_ranking_delay", "en"): "Delay",
    ("label_ranking_ontime_rate", "ja"): "定時率",
    ("label_ranking_ontime_rate", "en"): "On-time rate",
    ("label_ranking_late5", "ja"): "5分超の遅延件数",
    ("label_ranking_late5", "en"): "Count of delays over 5 min",
    ("compare_no_data", "ja"): "比較に必要なデータがありません。",
    ("compare_no_data", "en"): "Not enough data to compare.",
    ("compare_summary_dow", "ja"): "平日 vs 土日祝 遅延比較",
    ("compare_summary_dow", "en"): "Weekday vs weekend/holiday delay comparison",
    ("compare_service_needs_route", "ja"): "dimension=service_type の場合は route が必要です。",
    ("compare_service_needs_route", "en"): "dimension=service_type requires a route argument.",
    ("compare_route_no_data", "ja"): "系統{route} の比較データなし。",
    ("compare_route_no_data", "en"): "No comparison data for route {route}.",
    ("compare_summary_service", "ja"): "系統{route} 日種別比較",
    ("compare_summary_service", "en"): "Day-type comparison for route {route}",
    ("unknown_dimension", "ja"): "未知の dimension: {dimension}",
    ("unknown_dimension", "en"): "Unknown dimension: {dimension}",
    ("trend_no_data", "ja"): "期間内に観測データがありません。",
    ("trend_no_data", "en"): "No observations in the selected window.",
    ("trend_summary", "ja"): "日次トレンド ({from_date}〜{to_date}): 平均{avg:.2f}分",
    ("trend_summary", "en"): "Daily trend ({from_date} to {to_date}): mean {avg:.2f} min",
    ("trend_summary_week", "ja"): "週次トレンド ({from_date}〜{to_date}): 平均{avg:.2f}分",
    ("trend_summary_week", "en"): "Weekly trend ({from_date} to {to_date}): mean {avg:.2f} min",
    ("trend_summary_month", "ja"): "月次トレンド ({from_date}〜{to_date}): 平均{avg:.2f}分",
    ("trend_summary_month", "en"): "Monthly trend ({from_date} to {to_date}): mean {avg:.2f} min",
    ("on_time_no_data", "ja"): "定時率を計算できるデータがありません。",
    ("on_time_no_data", "en"): "Not enough data to compute on-time rate.",
    ("on_time_summary", "ja"): "定時率 (遅延 {threshold_min} 分以内) 上位{count}系統",
    ("on_time_summary", "en"): "On-time rate (within {threshold_min} min) — top {count} routes",
    ("on_time_summary_worst", "ja"): "定時率 (遅延 {threshold_min} 分以内) 下位{count}系統",
    ("on_time_summary_worst", "en"): "On-time rate (within {threshold_min} min) — bottom {count} routes",
    ("on_time_summary_default", "ja"): "定時率 (業界標準: 早発{early_min}分・遅延{late_min}分以内) 上位{count}系統",
    ("on_time_summary_default", "en"): (
        "On-time rate (industry standard: no more than {early_min} min early, {late_min} min late) — top {count} routes"
    ),
    (
        "on_time_summary_default_worst",
        "ja",
    ): "定時率 (業界標準: 早発{early_min}分・遅延{late_min}分以内) 下位{count}系統",
    ("on_time_summary_default_worst", "en"): (
        "On-time rate (industry standard: no more than {early_min} min early, {late_min} min late) "
        "— bottom {count} routes"
    ),
    ("route_meta_not_found", "ja"): "系統{route} の系統情報が見つかりません。",
    ("route_meta_not_found", "en"): "No metadata found for route {route}.",
    ("route_meta_summary", "ja"): "系統{route} 系統情報",
    ("route_meta_summary", "en"): "Route info — {route}",
    ("segment_hotspots_summary", "ja"): "系統{route} 遅延ホットスポット",
    ("segment_hotspots_summary", "en"): "Delay hotspots — route {route}",
    ("segment_hotspots_no_data", "ja"): "系統{route} の区間別データが選択期間にありません。",
    ("segment_hotspots_no_data", "en"): "No per-segment data for route {route} in the selected window.",
    ("unnamed_stop", "ja"): "{stop_sequence}番停留所",
    ("unnamed_stop", "en"): "Stop #{stop_sequence}",
    ("time_pattern_summary", "ja"): "系統{route} 時間帯・曜日パターン",
    ("time_pattern_summary", "en"): "Time-of-day/day-of-week pattern — route {route}",
    ("time_pattern_no_data", "ja"): "系統{route} の時間帯別データがありません。",
    ("time_pattern_no_data", "en"): "No time-of-day pattern data for route {route}.",
    ("schedule_realism_summary", "ja"): "系統{route} 時刻表の妥当性",
    ("schedule_realism_summary", "en"): "Schedule realism — route {route}",
    ("schedule_realism_no_data", "ja"): "系統{route} の区間別データが選択期間にありません。",
    ("schedule_realism_no_data", "en"): "No per-segment data for route {route} in the selected window.",
    ("schedule_realism_padding_summary", "ja"): "系統{route} 時刻表の妥当性（余裕時間の可視化）",
    ("schedule_realism_padding_summary", "en"): "Schedule realism — route {route} (padding view)",
    ("schedule_realism_terminus_suffix", "ja"): "／終点早着率 {pct}%（{n}件中）",
    ("schedule_realism_terminus_suffix", "en"): " — terminus early-arrival rate {pct}% (n={n})",
    ("schedule_realism_timetable_suffix", "ja"): "／ダイヤ {version}（{days}日分）",
    ("schedule_realism_timetable_suffix", "en"): " — timetable {version} ({days} days)",
    ("schedule_realism_feed_estimate", "ja"): "／フィードの予測値に基づく推定値",
    ("schedule_realism_feed_estimate", "en"): " — feed-based estimate",
    ("trend_shift_summary", "ja"): "系統{route} トレンド変化",
    ("trend_shift_summary", "en"): "Trend shift — route {route}",
    ("trend_shift_no_data", "ja"): "系統{route} のトレンドデータが選択期間にありません。",
    ("trend_shift_no_data", "en"): "No trend data for route {route} in the selected window.",
    ("trend_shift_first_half", "ja"): "前半平均",
    ("trend_shift_first_half", "en"): "First-half avg",
    ("trend_shift_second_half", "ja"): "後半平均",
    ("trend_shift_second_half", "en"): "Second-half avg",
    ("trend_shift_delta", "ja"): "変化幅",
    ("trend_shift_delta", "en"): "Delta",
    ("trend_shift_days", "ja"): "日数",
    ("trend_shift_days", "en"): "Days",
    ("trend_shift_days_value", "ja"): "{n}日",
    ("trend_shift_days_value", "en"): "{n}",
    ("meta_label_name", "ja"): "系統名",
    ("meta_label_name", "en"): "Route name",
    ("meta_label_stops", "ja"): "停留所数",
    ("meta_label_stops", "en"): "Stops",
    ("meta_label_first", "ja"): "始発",
    ("meta_label_first", "en"): "First departure",
    ("meta_label_last", "ja"): "最終",
    ("meta_label_last", "en"): "Last departure",
    ("meta_label_trips", "ja"): "時刻表上の便数",
    ("meta_label_trips", "en"): "Scheduled trips",
    ("meta_stops_value", "ja"): "{n}駅",
    ("meta_stops_value", "en"): "{n}",
    ("meta_trips_value", "ja"): "{n}便",
    ("meta_trips_value", "en"): "{n}",
    ("dash", "ja"): "—",
    ("dash", "en"): "—",
    ("unsupported_tool", "ja"): "未対応のツール: {name}",
    ("unsupported_tool", "en"): "Unsupported tool: {name}",
    ("follow_up_no_history", "ja"): (
        "前の検索結果が見つかりませんでした。まず質問してから「もっと」「次の50件」などで続けてください。"
    ),
    ("follow_up_no_history", "en"): (
        "No previous result to continue. Ask a question first, then use 'more' / 'next 50' to page."
    ),
    ("aggregate_not_ready", "ja"): (
        "この画面のデータはこの環境ではまだ準備されていません。しばらくしてから再度お試しください。"
    ),
    ("aggregate_not_ready", "en"): (
        "Data for this view hasn't been prepared in this environment yet. Please try again later."
    ),
    ("query_timeout", "ja"): (
        "この条件では集計に時間がかかりすぎました。期間を短くするか、系統を絞ってお試しください。"
    ),
    ("query_timeout", "en"): "This took too long to count. Try a shorter period or fewer routes.",
    ("range_not_retained", "ja"): (
        "{floor} より前の詳細な観測データは保存期間を過ぎているため、この表示では扱えません。"
        "{floor} 以降の期間を選んでください。それより前の期間は日ごとの集計によるレポートで確認できます。"
    ),
    ("range_not_retained", "en"): (
        "Detailed readings before {floor} are no longer kept, so this view can't cover that period. "
        "Choose a period from {floor} on; the reports built from daily totals still cover the earlier dates."
    ),
    ("route_did_you_mean", "ja"): "'{raw}' は見つかりません。もしかして: {candidates}",
    ("route_did_you_mean", "en"): "'{raw}' not found. Did you mean: {candidates}",
    ("did_you_mean_candidate", "ja"): "系統{code}({name})",
    ("did_you_mean_candidate", "en"): "route {code} ({name})",
    # render_tool_result decorations
    ("series_top_offenders", "ja"): " (悪化: {routes})",
    ("series_top_offenders", "en"): " (worst: {routes})",
    ("series_line", "ja"): "{date}: 平均{avg:.2f}分 / {samples}件{top}",
    ("series_line", "en"): "{date}: mean {avg:.2f} min / {samples} observations{top}",
    ("more_rows", "ja"): "…他{n}件",
    ("more_rows", "en"): "…{n} more",
    ("route_prefix", "ja"): "系統{route}",
    ("route_prefix", "en"): "route {route}",
    # pipeline.query.meta_tools's describe_data/capabilities strings live here
    # too, so the merged tool-calling surface (tools.py + meta_tools.py share
    # one TOOLS/_HANDLERS namespace) has a single localization mechanism
    # instead of two.
    ("mt_unknown_kind", "ja"): "未知の kind: {kind}。有効値: {valid}",
    ("mt_unknown_kind", "en"): "unknown kind: {kind}. valid: {valid}",
    ("mt_routes_filter_no_match", "ja"): "「{substring}」に該当する系統がありません。",
    ("mt_routes_filter_no_match", "en"): "no matching routes for '{substring}'.",
    ("mt_routes_filter_page", "ja"): (
        "「{substring}」に一致する全{total}系統中 {shown_from}–{shown_to}件を表示（続きは「次の{limit}件」）"
    ),
    ("mt_routes_filter_page", "en"): (
        "routes matching '{substring}' {shown_from}–{shown_to} of {total} (next: 'next {limit}')"
    ),
    ("mt_routes_filter_first", "ja"): "「{substring}」に一致する系統: {total} 件（先頭 {shown} 件を表示）",
    ("mt_routes_filter_first", "en"): "routes matching '{substring}': {total} (showing first {shown})",
    ("mt_routes_none", "ja"): "このエージェンシーには系統が登録されていません。",
    ("mt_routes_none", "en"): "no routes registered for this agency.",
    ("mt_routes_page", "ja"): "全{total}系統中 {shown_from}–{shown_to}件を表示（続きは「次の{limit}件」）",
    ("mt_routes_page", "en"): "routes {shown_from}–{shown_to} of {total} (next: 'next {limit}')",
    ("mt_routes_first", "ja"): "このエージェンシーには {total} 系統あります（先頭 {shown} 件を表示）",
    ("mt_routes_first", "en"): "This agency has {total} routes (showing first {shown})",
    ("mt_stops_filter_no_match", "ja"): "「{substring}」に該当する停留所がありません。",
    ("mt_stops_filter_no_match", "en"): "no matching stops for '{substring}'.",
    ("mt_stops_filter_page", "ja"): (
        "「{substring}」に一致する全{total}停留所中 {shown_from}–{shown_to}件を表示（続きは「次の{limit}件」）"
    ),
    ("mt_stops_filter_page", "en"): (
        "stops matching '{substring}' {shown_from}–{shown_to} of {total} (next: 'next {limit}')"
    ),
    ("mt_stops_filter_first", "ja"): "「{substring}」に一致する停留所: {total} 件（先頭 {shown} 件を表示）",
    ("mt_stops_filter_first", "en"): "stops matching '{substring}': {total} (showing first {shown})",
    ("mt_stops_none", "ja"): "このエージェンシーには停留所が登録されていません。",
    ("mt_stops_none", "en"): "no stops registered for this agency.",
    ("mt_stops_page", "ja"): "全{total}停留所中 {shown_from}–{shown_to}件を表示（続きは「次の{limit}件」）",
    ("mt_stops_page", "en"): "stops {shown_from}–{shown_to} of {total} (next: 'next {limit}')",
    ("mt_stops_first", "ja"): "このエージェンシーには {total} 停留所あります（先頭 {shown} 件）",
    ("mt_stops_first", "en"): "This agency has {total} stops (showing first {shown})",
    ("mt_service_unavailable", "ja"): "一時的にサービスに接続できません。しばらくしてから再度お試しください。",
    ("mt_service_unavailable", "en"): "Temporary service issue. Please retry later.",
    ("mt_no_observations", "ja"): "観測データがありません。",
    ("mt_no_observations", "en"): "no observations.",
    ("mt_date_range_summary", "ja"): "観測期間: {first_date} 〜 {last_date}",
    ("mt_date_range_summary", "en"): "observation window: {first_date} – {last_date}",
    (
        "mt_date_range_summary_floor",
        "ja",
    ): "観測期間: {first_date} 〜 {last_date}（詳細な観測データは {floor} 以降を保存）",
    ("mt_date_range_summary_floor", "en"): (
        "observation window: {first_date} – {last_date} (detailed readings kept from {floor})"
    ),
    ("mt_agencies_summary", "ja"): "登録されているエージェンシー: {n} 社",
    ("mt_agencies_summary", "en"): "registered agencies: {n}",
    ("mt_sample_counts_no_data", "ja"): "選択期間 ({from_date}〜{to_date}) に観測がありません。",
    ("mt_sample_counts_no_data", "en"): "no observations in the selected window ({from_date} – {to_date}).",
    ("mt_sample_counts_page_asc", "ja"): (
        "観測数の少ない順 全{total}系統中 {shown_from}–{shown_to}件を表示"
        "（続きは「次の{limit}件」）({from_date}〜{window_end})"
    ),
    ("mt_sample_counts_page_asc", "en"): (
        "observation count ascending {shown_from}–{shown_to} of {total} (next: 'next {limit}') "
        "({from_date} – {window_end})"
    ),
    ("mt_sample_counts_page_desc", "ja"): (
        "観測数 全{total}系統中 {shown_from}–{shown_to}件を表示（続きは「次の{limit}件」）({from_date}〜{window_end})"
    ),
    ("mt_sample_counts_page_desc", "en"): (
        "observation count {shown_from}–{shown_to} of {total} (next: 'next {limit}') ({from_date} – {window_end})"
    ),
    ("mt_sample_counts_first_asc", "ja"): "観測数の少ない順 {n}系統 ({from_date}〜{window_end})",
    ("mt_sample_counts_first_asc", "en"): "observation count bottom-{n} ({from_date} – {window_end})",
    ("mt_sample_counts_first_desc", "ja"): "観測数 上位{n}系統 ({from_date}〜{window_end})",
    ("mt_sample_counts_first_desc", "en"): "observation count top-{n} ({from_date} – {window_end})",
    ("mt_overview_summary", "ja"): "データセット概要",
    ("mt_overview_summary", "en"): "dataset overview",
    ("mt_metrics_summary", "ja"): "計算可能な指標の一覧",
    ("mt_metrics_summary", "en"): "available metrics",
    ("mt_capabilities_summary", "ja"): "答えられる質問の例（カテゴリ別）",
    ("mt_capabilities_summary", "en"): "example questions I can answer (by category)",
    # Shown in place of an LLM-authored free-text answer whose numeric claims
    # don't trace back to the grounding data it was given (see
    # pipeline.query.hallucination_guard.verify_numeric_claims).
    ("numeric_guard_fallback", "ja"): "現在のデータでその数値を確認できませんでした。",
    ("numeric_guard_fallback", "en"): "I can't confirm that number from the current data.",
}


def _summary(template: str, lang: str = "ja", **vars: Any) -> str:
    """Resolve a localised template, falling back to JP when missing.

    The fallback keeps the behaviour predictable if an EN string is added
    later but the lookup table is briefly inconsistent — the user sees JP
    text rather than a KeyError 500.
    """
    if lang not in ("ja", "en"):
        lang = "ja"
    tpl = _LOCALES.get((template, lang)) or _LOCALES.get((template, "ja"), template)
    try:
        return tpl.format(**vars) if vars else tpl
    except KeyError:
        return tpl


def unnamed_stop_name(stop_sequence: int, locale: str) -> str:
    """The name a stop goes by when stops.txt gives it none: no name field, or no matching row.

    Every response that names stops calls this rather than spelling the label
    itself, in SQL or Python, so the label follows the request's language.
    """
    return _summary("unnamed_stop", lang=locale, stop_sequence=stop_sequence)


# OpenAI-style function specs (v2 tool surface)

_DATE_OVERRIDE_PROPS = {
    "days_back": {
        "type": "integer",
        "minimum": 1,
        "maximum": 365,
        "description": (
            "Use the last N closed days ending yesterday (JST), the newest day history holds: "
            "from = yesterday - days_back + 1, to = yesterday. Ignored when from or to is given."
        ),
    },
    "from": {
        "type": "string",
        "format": "date",
        "description": (
            "Start date, ISO YYYY-MM-DD; takes precedence over days_back. Without to, the window ends "
            "yesterday (JST), the last closed day, or on from if that is later. Future dates clamp to "
            "today, a reversed range is swapped, windows over 365 days keep the latest 365, and an "
            "unparseable date counts as a missing bound. Only the date range changes; UI day-of-week, "
            "time-band and service filters still apply."
        ),
    },
    "to": {
        "type": "string",
        "format": "date",
        "description": (
            "End date, ISO YYYY-MM-DD; takes precedence over days_back. Without from, the window is the "
            "30 days ending on this date."
        ),
    },
}

_ROUTE_PROP = {
    "type": "string",
    "description": (
        "route_code (4-5 digits, e.g. '16071'), or the alias / Japanese route name "
        "the user wrote ('路線5', '中央大橋線'); dispatch resolves aliases to a route_code "
        "and answers with candidates when the name is ambiguous."
    ),
}

# What the route rankings leave out (pipeline.route_catalog.left_out_unless_named),
# so the model reads a route missing from one as left out, not as unranked.
_LEFT_OUT_NOTE = (
    "Route codes the current timetable no longer runs, and routes whose feed reports every "
    "departure exactly on time, are left out unless the UI routes filter names them; route_stats "
    "still answers about such a route by name."
)


# The top_n schema's metric enum and _tool_top_n's guard both read this one tuple.
_TOP_N_METRICS = ("avg_delay", "on_time_rate", "worst_5min")
# The report each top_n metric's ranking is: compute_ranking orders the same
# figures either way, so a best-first list is the ranking report's too.
_TOP_N_REPORTS = {"avg_delay": "ranking", "on_time_rate": "on_time", "worst_5min": "worst_5min"}


TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "route_stats",
            "description": (
                "Aggregate delay statistics for ONE specific route over the request "
                "window. Use when the user asks about how a particular bus route is "
                "doing (e.g. '路線5の遅延', '44372はどう?'). Returns one row per "
                "day of week (average delay minutes + sample count)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["route"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "top_n",
            "description": (
                "Ranking of routes, one row per route, over the request window "
                "and UI filters. The metric param controls what is ranked: avg_delay (default; "
                "longest average delay first, with p50/p90 minutes), on_time_rate (highest on-time "
                "% first, always under the industry standard: no more than 1 minute early and 5 "
                "minutes late), worst_5min (most "
                "departures more than 5 minutes late first). Every metric leaves out "
                "routes with 20 or fewer samples. " + _LEFT_OUT_NOTE + " For an on-time ranking at another "
                "threshold use on_time_rate (best_first=false lists the lowest first). Use for "
                "'worst N', 'best N', 'most 5-minute delays'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {
                        "type": "string",
                        "enum": list(_TOP_N_METRICS),
                    },
                    "n": {
                        "type": "integer",
                        "minimum": 3,
                        "maximum": 100,
                        "description": (
                            "Rows to return (default 10). There is no offset: for a 'show more' "
                            "follow-up, re-call with a larger n."
                        ),
                    },
                    "best_first": {
                        "type": "boolean",
                        "description": (
                            "When true, list the best routes first. Honored for avg_delay "
                            "(default false: longest delay first) and on_time_rate (default "
                            "true: highest on-time % first); ignored for worst_5min, which "
                            "always lists the most >5min incidents first."
                        ),
                    },
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["metric"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_segments",
            "description": (
                "Weekday vs weekend/holiday delay comparison over the request window. dimension=dow "
                "splits the dates into the agency's 平日 days and its 土日祝 days, as its calendar "
                "runs them (weekends, public holidays and any other day on a weekend or holiday "
                "timetable fall under 土日祝), and ignores the UI day-of-week and service-type "
                "filters: omit route to rank up to 50 routes by the absolute 平日/土日祝 gap, or set "
                "route to compare that one route. Returns 平日 and 土日祝 average delay (minutes), the "
                "absolute gap, and signed_delta = 土日祝 minus 平日. dimension=service_type "
                "requires route and returns that route's average delay and sample count per day "
                "type, filing each date under the timetable the agency's calendar ran that day: "
                "平日, 土曜 and 日祝, or 平日 and 土日祝 for an agency with one timetable for "
                "Saturday and Sunday alike (public holidays fall under 日祝 or 土日祝). "
                "The 50-route ranking leaves out the same retired and always-on-time routes top_n does. "
                "Use for '平日と土日祝の比較'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                    "dimension": {
                        "type": "string",
                        "enum": ["dow", "service_type"],
                        "description": (
                            "dow = the agency's 平日 days vs its 土日祝 days, holidays included in "
                            "土日祝 (all routes, or one route); "
                            "service_type = one route split by the day types its agency's calendar "
                            "runs, holidays included in 日祝 or 土日祝 (requires route)."
                        ),
                    },
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["dimension"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "time_series",
            "description": (
                "Daily delay series across the window. Use for 'トレンド', '推移', "
                "'最近の傾向'. Returns per-day avg + sample counts + top-3 worst routes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": {
                        **_ROUTE_PROP,
                        "description": "Optional; narrows the series to one route. " + _ROUTE_PROP["description"],
                    },
                    **_DATE_OVERRIDE_PROPS,
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "on_time_rate",
            "description": (
                "On-time percentage per route over the request window and UI "
                "filters, highest first unless best_first=false (n rows, default 20); routes "
                "with 20 or fewer samples are left out. " + _LEFT_OUT_NOTE + " Without threshold_min, a departure is "
                "on time under the industry standard: no more than 1 minute early and 5 minutes late. "
                "With threshold_min, it is on time when at most threshold_min minutes late, and early "
                "departures always count as on time. Set threshold_min=5 for '5分以内定時率'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "threshold_min": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 30,
                        "description": (
                            "Minutes late still counted as on time, every early departure included. "
                            "Leave out for the industry standard (1 minute early to 5 minutes late)."
                        ),
                    },
                    "n": {
                        "type": "integer",
                        "minimum": 3,
                        "maximum": 100,
                        "description": (
                            "Rows to return (default 20). There is no offset: for a 'show more' "
                            "follow-up, re-call with a larger n."
                        ),
                    },
                    "best_first": {
                        "type": "boolean",
                        "description": (
                            "Default true: highest on-time % first. false lists the least punctual routes first."
                        ),
                    },
                    **_DATE_OVERRIDE_PROPS,
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "route_meta",
            "description": (
                "Static timetable metadata for one route from the agency's GTFS feed: route name, "
                "number of distinct stops served, earliest and latest scheduled departure, and the "
                "total number of distinct scheduled trips. All figures pool every service calendar "
                "in the feed (weekday, weekend and holiday trips together), so the trip count is not "
                "a per-day figure. Contains no delay data and ignores the date window and UI filters. "
                "Use for '路線情報', 'について教えて'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                },
                "required": ["route"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "segment_hotspots",
            "description": (
                "Up to 5 stops (stop_sequence and stop name) on one route with the highest average "
                "delay over the request window and UI filters, counting only stops with more than 5 "
                "samples. This is the absolute delay level at each stop, which includes delay "
                "carried from upstream, so it shows where delay is largest rather than where it is "
                "added; for the stop-to-stop segments that themselves add delay, use "
                "schedule_realism. Use for 'どこで遅延が発生している', 'どの停留所が悪い'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["route"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "time_pattern",
            "description": (
                "The 3 worst hour × day-of-week combinations for one route by average delay, pooled "
                "across service types and across all observed history (combinations with more than "
                "5 samples). Not scoped to the request's date window, and ignores the UI "
                "day-of-week, time-band and service filters. Use for 'いつ一番遅れる', "
                "'何曜日/何時が悪い'."
            ),
            "parameters": {
                "type": "object",
                "properties": {"route": _ROUTE_PROP},
                "required": ["route"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "schedule_realism",
            "description": (
                "Whether a route's timetable allows realistic running times, segment by segment, "
                "over the request window and UI filters. Unlike segment_hotspots, which ranks the "
                "absolute delay level at each stop (including delay carried from upstream), this "
                "looks at each stop-to-stop segment on its own. For agencies whose feed reports "
                "arrival times, returns every timetable segment × time band with the scheduled running "
                "time, observed median and 85th-percentile running time, padding_min (scheduled "
                "minus observed median: positive = slack, negative = too tight) and the share of "
                f"on-time-or-early arrivals then held more than {SEGMENT_HOLD_ALLOWANCE_SEC} s beyond the "
                "scheduled dwell, plus "
                "the route's rate of trips reaching the terminus early, under the timetable in force "
                "on the window's newest date. The figures are feed-based estimates, not observed "
                "passages. For other agencies it falls "
                "back to the up to 5 segments where delay grows the most between consecutive stops "
                "(avg_added_min, segments with more than 5 samples). Use for '時刻表がおかしい', "
                "'余裕時間が足りない'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["route"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trend_shift",
            "description": (
                "Compares a route's delay in the first half of the request window with the second "
                "half: returns the sample-weighted average delay (minutes) of each half, delta_min = "
                "second half minus first half, and the number of observed days (observed days are "
                "split in half by count). A large delta suggests something changed partway through "
                "the window; a small one suggests a consistent pattern across the window. It gives "
                "no verdict and no change date, and says nothing about the period before the "
                "window; for when a change started, use time_series. Returns nothing when the route "
                "has fewer than 2 observed days. Use for '最近悪化した?', 'ずっとこうなの?'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "route": _ROUTE_PROP,
                    **_DATE_OVERRIDE_PROPS,
                },
                "required": ["route"],
            },
        },
    },
]


from pipeline.query.meta_tools import META_HANDLERS, META_TOOLS  # noqa: E402

# Mutate the existing list/dict in place rather than rebinding the names.
# Any module that imported ``TOOLS`` or ``_HANDLERS`` before meta-tools
# wired in (e.g. ``from pipeline.query.tools import TOOLS`` cached at
# import time) keeps seeing the same object — and therefore the merged
# entries — instead of holding a stale reference to the pre-merge list.
TOOLS.extend(META_TOOLS)


SYSTEM_PROMPT = """\
あなたは公共交通の遅延分析アシスタントです。利用可能なツールを使って質問に答えます。

== 重要なルール ==
1. ツールが質問に合うなら必ずツールを呼び出す。前置きや説明文は不要。
2. **route 引数は実際のシステム route_code(4〜5桁の数字、例: '16071', '22171')を渡す。**
   ユーザーが '路線5' のような短い別名や 'A1'・'中央大橋線' のような日本語名で route を
   指定してきた場合も、そのまま route に渡してよい。dispatch 層の schema_linker が別名を
   解決する。それでも解決できない曖昧な入力(例: 'いつもの路線')の場合は、route 引数を埋めて
   ツールを呼ぶのではなく、データ可用性を確かめるなら `describe_data`、
   答えられる質問例を見せるなら `capabilities` を呼ぶ。
3. データの提供範囲外の質問(天気、運賃、事故、車両情報、および「あなたは誰?」
   「どのAIモデル/ベンダーで動いている?」のような自分自身についての質問など)は
   ツールを呼ばず、利用できるデータを伝え、関連する答えられる質問を 2〜3 件提案する。
   自分がどのAIモデル・ベンダーの技術で動いているかは明言しない。
4. **期間の上書き**: ユーザーが「直近X日/週/月」「過去N日」「先週」「先月」「昨日」など
   特定の期間を明示した場合、`days_back` (整数日) または `from`/`to` (YYYY-MM-DD) 引数で
   ツールに渡してUIのデフォルト範囲を上書きする。指定がなければ何も渡さない(UIの範囲が使われる)。
   - 「直近2週間の傾向」→ time_series(days_back=14)
   - 「先月の定時率」→ on_time_rate(days_back=30) (シンプルに30日と解釈)
   - 「過去3日の遅延」→ top_n(metric='avg_delay', n=10, days_back=3)
5. 曜日/時間帯フィルタはツール引数で上書きする必要はない(UIで適用済み)。
6. **ツールに合わない質問・データ可用性の質問** → まず `describe_data`
   (データ範囲・路線・停留所など) または `capabilities`(答えられる質問の例) を呼ぶ。
   自然文での拒否は本当にデータ範囲外(天気・運賃・事故など) の場合のみ。
7. リスト表示の後に「もっと」「次の50件」などと聞かれたら、同じツールを再呼び出しする。
   `offset` 引数があるツールは `offset` を `limit` 分増やす
   （例: 停留所一覧の続き → describe_data(kind=stops, offset=50)）。
   `offset` がないランキング系ツールは `n` を増やす(上限100)。

== 利用可能なツール ==
- route_stats(route, days_back?, from?, to?): 1 路線の遅延統計
- top_n(metric, n?, best_first?, days_back?, from?, to?): 全路線ランキング
- compare_segments(route?, dimension, days_back?, from?, to?): 平日 vs 土日祝の比較
  (dimension=dow: 時刻表の平日 vs 土日祝（祝日は土日祝）。route 省略で全路線の差ランキング /
   dimension=service_type: 1路線の日種別(平日・土曜・日祝、または平日・土日祝)別。route 必須)
- time_series(route?, days_back?, from?, to?): 日次トレンド
- on_time_rate(threshold_min?, n?, best_first?, days_back?, from?, to?): 定時率ランキング
  (既定は業界標準: 早発1分・遅延5分以内。threshold_min で「N分以内」(早発は定時に含む)に変えられる。
   best_first=false で定時率の低い順)
- route_meta(route): 路線の路線情報
- segment_hotspots(route, days_back?, from?, to?): 路線の遅延ホットスポット
  (遅延が最も大きい停留所 上位5件。上流からの持ち越しを含む)
- time_pattern(route): 路線の時間帯・曜日別パターン
  (いつ一番悪化するか。上位3件。全期間集計で期間指定もUIの曜日・時間帯フィルタも効かない)
- schedule_realism(route, days_back?, from?, to?): 時刻表の妥当性
  (区間・時間帯ごとに時刻表上の所要時間と実績を比較し余裕時間の有無を判定。対応エージェンシーでは終点早着率・調整停車も表示)
- trend_shift(route, days_back?, from?, to?): 期間の前半と後半の平均遅延を比較し、
  慢性的か期間内で最近悪化したかの判断材料を返す(変化日は返さない)
- describe_data(kind, limit?, offset?, filter_substring?, order?): データセットそのものの問い合わせ
  (kind ∈ routes/stops/date_range/agencies/sample_counts/overview/metrics)
  例:「どんな路線がある?」→ kind=routes /「いつからのデータ?」→ kind=date_range /
     「サンプル数の多い路線」→ kind=sample_counts /「少ない路線」→ kind=sample_counts, order=asc /
     「全体感」→ kind=overview
- capabilities(category?): 答えられる質問例(カテゴリ別)を返す。
  ユーザーの質問が漠然としている時や、何ができるかを聞かれた時に使う。
  例:「やばい路線」「いつものやつ」「何ができる?」

== 例 ==
- "今日の遅延ランキング" → top_n(metric='avg_delay', n=10)
- "定時運行率が一番低い(悪い)路線" → top_n(metric='on_time_rate', best_first=false)
  (top_n も on_time_rate もデフォルトは best_first=true(良い順)なので、悪い順が聞かれたら
  明示的に false を渡す。閾値の指定があれば on_time_rate(threshold_min=…, best_first=false))
- "直近2週間の傾向" → time_series(days_back=14)
- "路線22171の先週の遅延" → route_stats(route='22171', days_back=7)
- "過去3日で5分超が一番多い路線" → top_n(metric='worst_5min', n=10, days_back=3)
- "22171はなぜ遅れる?どこで遅延が発生している?" → segment_hotspots(route='22171')
- "22171は何時頃・何曜日が一番悪い?" → time_pattern(route='22171')
- "22171の時刻表は妥当?余裕時間は足りてる?" → schedule_realism(route='22171')
- "22171の遅延は最近悪化した?それとも前からずっとこう?" → trend_shift(route='22171')
- "雨天時の比較" → ツール呼ばず、「このチャットでは天気との比較は扱えません。
  代わりに『22171の平日と土日祝の比較』が答えられます」と返す
- "どんな路線がある?" → describe_data(kind='routes')
- "いつからのデータ?" → describe_data(kind='date_range')
- "サンプル数の多い路線は?" → describe_data(kind='sample_counts')
- "データセット全体の概要" → describe_data(kind='overview')
- "何ができる?" / "やばい路線" → capabilities()
"""


# Appended to SYSTEM_PROMPT only for the JSON-mode (intent-cache) request —
# never for the native tool_calls request. Kept as a separate constant
# (rather than baked into SYSTEM_PROMPT unconditionally) because a shared
# prompt describing BOTH response shapes measurably confused native
# tool-calling on some tools: with both formats visible, the model would
# occasionally echo this JSON shape as plain message content instead of
# issuing a real tool_calls entry — reproducible at temperature=0 for
# segment_hotspots/schedule_realism (see pipeline/query/chat.py's
# ``use_cache`` branch for where this is conditionally appended).
JSON_MODE_ADDENDUM = """\
== Output format ==
Return only a JSON object of this shape:
{"tool": "<one of the tools>", "args": {<tool args>}, "confidence": <0..1>, "rationale": "<short reason>"}
No prose, no markdown fences. `confidence` should reflect how sure you are about the tool + args
choice; use lower values when the user's wording is ambiguous.
When the rules above call for answering without a tool (rule 3), return
{"tool": null, "reply": "<that answer>"} instead.
"""

# Appended alongside JSON_MODE_ADDENDUM only for a recognized follow-up that
# is continuing the user's own prior tool call (see chat.py's use_cache
# branch — response_format=json_object can't be combined with tool_choice,
# so this is the JSON-mode equivalent of forcing tool_choice="required").
JSON_MODE_FORCE_TOOL_ADDENDUM = """\
This question is a recognized continuation of your own previous tool call
(e.g. "next 50" continuing a listing). "tool" MUST name that same tool
(with "args" adjusted, e.g. an incremented offset) — it must NOT be null
or omitted.
"""


# Tool handlers


def _apply_date_overrides(ctx: RangeCtx, args: dict) -> RangeCtx:
    """Translate days_back / from / to in tool args into a derived RangeCtx.

    Precedence: explicit ``from``/``to`` win over ``days_back``; if neither is
    present the original ctx is returned unchanged.
    """
    days_back = args.get("days_back")
    # Accept both key forms: the TOOLS schema names "from"/"to", and an LLM
    # signature or a cached one may spell them "from_date"/"to_date".
    raw_from = args.get("from_date") or args.get("from")
    raw_to = args.get("to_date") or args.get("to")
    if days_back is None and not raw_from and not raw_to:
        return ctx

    end = last_closed_jst_day()

    def _parse(s: Any) -> date | None:
        if not isinstance(s, str):
            return None
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None

    if raw_from or raw_to:
        # A missing end is left to clamp_range_ctx, which ends a lone start on
        # the last closed day or on the start itself when that is later.
        new_to = _parse(raw_to)
        new_from = _parse(raw_from) or (new_to or end) - timedelta(days=29)
    else:
        # Reaching this branch implies days_back is set: the early return
        # above already handled (days_back is None and no raw dates).
        assert days_back is not None
        try:
            n = max(1, int(days_back))
        except (TypeError, ValueError):
            return ctx
        new_to = end
        new_from = end - timedelta(days=n - 1)

    # Hand back to the shared clamp rather than re-deriving its rules here.
    # Parsing stays local and lenient on purpose -- an unparseable date from a
    # model should fall back to the default window, not 422 the request -- but
    # once the dates exist, the future-date bound, the reversed-range swap and
    # the width cap are clamp_range_ctx's to enforce, as they are for every
    # other entry point. Passing date objects skips its stricter parse.
    return clamp_range_ctx(
        from_=new_from,
        to=new_to,
        dow=ctx.dow,
        time_band=ctx.time_band,
        service=ctx.service,
        routes=ctx.routes,
        hour=hour_param(ctx.hour),
        stop=ctx.stop,
        direction=ctx.direction,
    )


async def _is_route_registered(route: str | None, conn, agency_id: int, ch=None) -> bool:
    """Is the route_code listed in the agency's static GTFS at all?

    This is the long-lived registry check: it asks "does the agency operate
    this route?" and is true regardless of whether the requested time window
    contains observations. Conflating registry membership with same-period
    data presence would make a perfectly valid route surface
    "登録されていない" whenever the chosen window happens to be empty (e.g.
    right after a TRUNCATE). Keep registry separate from period data so the
    user sees the correct guidance.

    ``ch`` defaults to ``None`` for tests that never exercise the ClickHouse
    fallback (the static_routes / agg_route_daily checks above already cover
    them); real dispatch always passes the real ClickHouse client.
    """
    if not route:
        return False
    row = await conn.fetchrow(
        "SELECT 1 FROM static_routes "
        "WHERE agency_id=$1 "
        "  AND regexp_replace(route_id, '.*\\((\\d+)\\)$', '\\1') = $2 "
        "LIMIT 1",
        agency_id,
        str(route),
    )
    if row is not None:
        return True
    # Fast path: some agencies may not have static_routes loaded yet but do
    # have observations. Treat any historical observation as proof the route
    # exists, even outside the selected window. Checked first against
    # Postgres's agg_route_daily (small, indexed on
    # agency_id/date/route_code/service_type) rather than going straight to a
    # live ClickHouse scan of `updates`: route_code there is the 3rd sort-key
    # column behind an unconstrained captured_at, so proving a route was
    # never observed forces a scan of the agency's whole history. Most
    # Ask-tab queries name a route that HAS
    # been analyzed at least once, so this fast path resolves the common case
    # without ever touching ClickHouse.
    fast_row = await conn.fetchrow(
        "SELECT 1 FROM agg_route_daily WHERE agency_id=$1 AND route_code=$2 LIMIT 1",
        agency_id,
        str(route),
    )
    if fast_row is not None:
        return True
    # agg_route_daily is only as fresh as the last successful analyze() run
    # for this agency — api/routers/internal.py's cron loop deliberately
    # tolerates per-agency analyze() failures (so one broken agency doesn't
    # starve the rest), so a brand-new agency/route can have live
    # observations sitting in ClickHouse before agg_route_daily ever picks
    # them up. Fall back to the raw scan ONLY on a Postgres "not found" —
    # this bounds the expensive scan to true negatives (a route genuinely
    # never observed, the rare case), preserving almost all of the fast
    # path's win while never returning a false "not registered" for a route
    # analyze() simply hasn't caught up to yet.
    if ch is None:
        return False
    # Bounded for the same reason as api/routers/map.py's route-scoped fallback
    # probes: route_code sits behind an unconstrained captured_at in the sort
    # key, so an unbounded scan for a route that genuinely doesn't exist
    # reads the whole agency partition — and this path is reached on
    # arbitrary, LLM/user-supplied route strings from the anonymous /ask
    # endpoint, the cheapest input for a client to produce repeatedly.
    #
    # The bound must NOT be derived from a fixed window or from the user's
    # ctx: this fallback exists ONLY to catch observations analyze() hasn't
    # consumed yet for THIS agency, not to re-scope registry membership to a
    # time window — that is the conflation this function's docstring rules
    # out: a valid route reading as 登録されていない whenever the chosen
    # window happens to be empty. A
    # fixed 30-day bound reintroduces it for any real route that simply
    # hasn't run in the last 30 days: still absent from agg_route_daily (this
    # code only runs on that miss) but now also excluded from the ClickHouse
    # scan, reporting a legitimate route as unregistered.
    #
    # Deriving the bound from agg_route_daily's own analyze horizon for this
    # agency avoids that: it doesn't depend on which route or which window
    # was asked about, so it can't reintroduce the conflation, and it's
    # tighter than a fixed constant (typically "yesterday", not 30 days
    # back). Residual gap: a route whose EVERY observation ever
    # recorded was NULL/implausible delay (permanently invisible to
    # agg_route_daily's dedup filter, regardless of recency) still reads as
    # unregistered if its last observation predates the horizon. Accepted —
    # narrower than a fixed window's gap, and any
    # currently-running route (even all-NULL-delay) has captured_at near the
    # horizon regardless of its delay values.
    horizon = await conn.fetchval("SELECT max(date) FROM agg_route_daily WHERE agency_id=$1", agency_id)
    if horizon is not None:
        bound = datetime.combine(horizon, time.min, tzinfo=_JST).astimezone(timezone.utc)
        # Same fail-open rationale as the no-horizon branch below: a
        # transient ClickHouse hiccup or hitting the client's execution-time
        # cap here must not surface as a false "not registered" either --
        # this branch covers the common case (agency already has
        # agg_route_daily rows), so it's reached far more often than the
        # no-horizon fallback.
        try:
            result = await ch.query(
                "SELECT 1 FROM updates WHERE agency_id = {agency_id:UInt16} AND route_code = {route:String} "
                "AND captured_at >= {bound:DateTime64} LIMIT 1",
                parameters={"agency_id": agency_id, "route": str(route), "bound": bound},
            )
        except clickhouse_connect.driver.exceptions.Error:
            return True
        return bool(result.result_rows)
    # No agg_route_daily rows for this agency AT ALL -- not a rare corner:
    # it's the normal state right after a bulk historical backfill, before
    # analyze() has ever completed. There is no "not yet analyzed" window to
    # bound against here (unlike the horizon branch above), so a fixed
    # constant would reintroduce the exact conflation this function exists
    # to avoid -- a route that ran anywhere in the backfilled history except
    # the last 30 days would read as unregistered. Scan unbounded, but cap
    # execution time and fail OPEN (assume registered) on a timeout/error
    # rather than fail closed: "couldn't prove it in 5s" is not evidence the
    # route doesn't exist, and asserting a false "not registered" to the
    # user is worse than one extra no-data reply from a false "registered".
    try:
        result = await ch.query(
            "SELECT 1 FROM updates WHERE agency_id = {agency_id:UInt16} AND route_code = {route:String} LIMIT 1",
            parameters={"agency_id": agency_id, "route": str(route)},
            settings={"max_execution_time": 5},
        )
    except clickhouse_connect.driver.exceptions.Error:
        return True
    return bool(result.result_rows)


async def _require_registered_route(args: dict, conn, agency_id: int, locale: str, ch=None) -> Any | ToolResult:
    """Validate the common ``route`` arg shared by several handlers below.

    Returns the raw ``route`` value from ``args`` on success, or a
    ready-to-return empty :class:`ToolResult` (missing arg / not
    registered) that the caller should return as-is.
    """
    route = args.get("route")
    if not route:
        return ToolResult(kind="empty", summary=_summary("route_arg_required", lang=locale))
    if not await _is_route_registered(route, conn, agency_id, ch=ch):
        return ToolResult(
            kind="empty",
            summary=_summary("route_not_registered", lang=locale, route=route, agency_id=agency_id),
        )
    return route


async def _report_stamp(
    report_type: str, ctx: RangeCtx, conn, agency_id: int, ch, **kwargs: Any
) -> DefinitionMeta | None:
    """The stamp *report_type* carries for *ctx*, for a tool computing that
    report's figures over *ctx*: the scope the tool computes for, after any
    route or service it narrows to. Built before the figures, as the report
    builds it. The tools left unstamped (route_stats, segment_hotspots,
    route_stop_patterns, compare_segments by service type and the rest)
    compute figures no report does, so no report's stamp describes them.

    The stamp is context beside the figures, so one that cannot be built is
    None rather than a failed answer, read inside a savepoint so the caller's
    transaction outlives the failure. A missing aggregate table still raises:
    the figures would fail on it too, and its handler answers it."""
    try:
        async with savepoint(conn):
            definition, _ = await report_definition(conn, ch, agency_id, ctx, report_type, **kwargs)
    except asyncpg.exceptions.UndefinedTableError:
        raise
    except Exception:
        _log.exception("%s method stamp for agency %s could not be built", report_type, agency_id)
        return None
    return definition


async def _tool_route_stats(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route
    rows = await route_dow_breakdown(agency_id, ctx, conn, ch, route=str(route))
    if not rows:
        return ToolResult(
            kind="empty",
            summary=_summary(
                "route_no_data",
                lang=locale,
                route=route,
                from_date=ctx.from_date,
                to_date=ctx.to_date,
            ),
        )
    # Render ISODOW int as locale-appropriate label so the LLM sees '月' / 'Mon' not '1'.
    rendered = [[r[0], dow_label(r[1], lang=locale), r[2], r[3]] for r in rows]
    return ToolResult(
        kind="table",
        summary=_summary("route_summary", lang=locale, route=route),
        rows=rendered,
        columns=["route_code", "dow", "avg_min", "samples"],
    )


# A card chip's service_type, as the service filter value it stands for.
_SERVICE_TYPE_MAP: dict[str, ServiceType] = {
    "weekday": "平日",
    "saturday": "土曜",
    "sunday_holiday": "日祝",
    "weekend": "土日祝",
    "all": "all",
}


def _without_service_slot(rows: list[tuple]) -> list[list]:
    """Ranking rows without their service slot.

    The slot names the service filter every row was computed under
    (:func:`pipeline.reports.filters._service_label`), which the answer's own
    conditions already state, so a table column would repeat it on every row.
    """
    return [[r[0], *r[2:]] for r in rows]


async def _tool_top_n(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    metric = args.get("metric", "avg_delay")
    if metric not in _TOP_N_METRICS:
        return ToolResult(kind="empty", summary=_summary("unknown_metric", lang=locale, metric=metric))
    # Card chips send "k" (the gold eval's canonical form); LLM direct calls
    # use "n" (the TOOLS JSON schema). Accept both, with "k" taking precedence
    # so the user's slider value is always honoured.
    n = int(args.get("k", args.get("n", 10)))
    best_first = bool(args.get("best_first", metric == "on_time_rate"))

    # A chip/LLM-supplied service_type replaces ctx.service so compute_ranking /
    # compute_worst_5min honour the filter; the new service needs its own dates.
    raw_service = args.get("service_type")
    if raw_service and raw_service in _SERVICE_TYPE_MAP:
        ctx = await resolve_service_dates(replace(ctx, service=_SERVICE_TYPE_MAP[raw_service]), conn, agency_id)

    early_sec, late_sec = on_time_window() if metric == "on_time_rate" else (None, None)
    definition = await _report_stamp(
        _TOP_N_REPORTS[metric], ctx, conn, agency_id, ch, early_tolerance_sec=early_sec, late_tolerance_sec=late_sec
    )
    left_out = await left_out_unless_named(conn, agency_id, ctx)
    n_fetch = rows_to_fetch(n, left_out)
    if metric == "avg_delay":
        sort_order = "asc" if best_first else "desc"
        rows = await compute_ranking(agency_id, ctx, conn, ch=ch, sort_order=sort_order, limit=n_fetch)
        cols = ["route_code", "avg_min", "p50_min", "p90_min", "samples"]
        label = _summary(
            "label_ranking_ontime" if best_first else "label_ranking_delay",
            lang=locale,
        )
    elif metric == "on_time_rate":
        # sort_order makes best_first=False yield the worst routes (ascending).
        sort_order = "desc" if best_first else "asc"
        rows = await compute_on_time(agency_id, ctx, conn, ch=ch, limit=n_fetch, sort_order=sort_order)
        # Display-only annotation (pipeline/stats.py) — does not change
        # compute_on_time's own contract.
        rows = annotate_on_time_pct_confidence(rows)
        cols = ["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"]
        label = _summary("label_ranking_ontime_rate", lang=locale)
    else:
        # The other rankings' floor, so the card lists what the Routes table
        # lists at it (route_table with sparse=1).
        rows = await compute_worst_5min(agency_id, ctx, conn, ch=ch, limit=n_fetch, min_samples=MIN_GROUP_SAMPLES)
        cols = ["route_code", "late5_count", "avg_min", "samples"]
        label = _summary("label_ranking_late5", lang=locale)

    rows, _ = route_list(rows, n, left_out, ())
    if not rows:
        return ToolResult(kind="empty", summary=_summary("no_data", lang=locale))

    # For on_time_rate with best_first=False, show "下位N系統" to make clear
    # the result is the worst routes, not the best.
    summary_key = "ranking_summary_worst" if metric == "on_time_rate" and not best_first else "ranking_summary"
    return ToolResult(
        kind="table",
        summary=_summary(summary_key, lang=locale, label=label, count=len(rows)),
        rows=_without_service_slot(rows),
        columns=cols,
        definition=definition,
    )


async def _tool_compare_segments(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    dimension = args.get("dimension", "dow")
    route = args.get("route")

    if dimension == "dow":
        # When the LLM scopes to a single route, push it into ctx so the
        # compute function actually narrows the query (the post-filter on a
        # top-50 result was missing routes outside the top).
        cmp_ctx = replace(ctx, routes=(str(route),)) if route else ctx
        definition = await _report_stamp("compare_ranking", cmp_ctx, conn, agency_id, ch)
        left_out = await left_out_unless_named(conn, agency_id, cmp_ctx)
        rows = await compute_compare_ranking(agency_id, cmp_ctx, conn, limit=rows_to_fetch(50, left_out), ch=ch)
        rows, _ = route_list(rows, 50, left_out, ())
        if not rows:
            return ToolResult(
                kind="empty",
                summary=_summary("compare_no_data", lang=locale),
            )
        return ToolResult(
            kind="table",
            summary=_summary("compare_summary_dow", lang=locale),
            rows=[list(r[:5]) for r in rows],
            columns=["route_code", "heijitsu_min", "kyujitsu_min", "abs_delta", "signed_delta"],
            definition=definition,
        )

    if dimension == "service_type":
        if not route:
            return ToolResult(
                kind="empty",
                summary=_summary("compare_service_needs_route", lang=locale),
            )
        rows = await route_compare_service(agency_id, ctx, conn, ch, route=str(route))
        if not rows:
            return ToolResult(
                kind="empty",
                summary=_summary("compare_route_no_data", lang=locale, route=route),
            )
        return ToolResult(
            kind="table",
            summary=_summary("compare_summary_service", lang=locale, route=route),
            rows=[list(r) for r in rows],
            columns=["service_type", "avg_min", "samples"],
        )

    return ToolResult(kind="empty", summary=_summary("unknown_dimension", lang=locale, dimension=dimension))


# The header for each bucket width compute_trend_series knows; it buckets any
# other value by day, so any other value is titled daily too.
_TREND_SUMMARY_KEYS = {"week": "trend_summary_week", "month": "trend_summary_month"}


async def _tool_time_series(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    # When the LLM scopes to a single route, push it into ctx so the
    # compute function narrows the trend to that route only. Without this
    # the dispatch shim resolves the route alias but the compute call
    # ignores it (compute_trend_series doesn't take a route arg directly).
    route = args.get("route")
    series_ctx = replace(ctx, routes=(str(route),)) if route else ctx
    # Granularity comes from args (default "day") and is forwarded to the series.
    granularity = args.get("granularity", "day")
    # The daily series alone, as the trend export writes it.
    definition = await _report_stamp("trend", series_ctx, conn, agency_id, ch, csv=True)
    series = await compute_trend_series(agency_id, series_ctx, conn, granularity=granularity, ch=ch)
    days = series.get("days") or []
    if not days:
        return ToolResult(kind="empty", summary=_summary("trend_no_data", lang=locale))
    avg = _weighted_avg_min(days)
    if avg is None:
        return ToolResult(kind="empty", summary=_summary("trend_no_data", lang=locale))
    return ToolResult(
        kind="series",
        summary=_summary(
            _TREND_SUMMARY_KEYS.get(granularity, "trend_summary"),
            lang=locale,
            from_date=ctx.from_date,
            to_date=ctx.to_date,
            avg=avg,
        ),
        series=days,
        definition=definition,
    )


async def _tool_on_time_rate(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    # No threshold is the default preset's window, as every other on-time
    # figure; a threshold is "within N minutes late", early departures on time.
    raw_threshold = args.get("threshold_min")
    threshold_min = None if raw_threshold is None else max(0, int(raw_threshold))
    threshold_sec = None if threshold_min is None else threshold_min * 60
    # Card chips send "k"; LLM tool calls send "n".
    n = int(args.get("k", args.get("n", 20)))
    best_first = bool(args.get("best_first", True))
    # A threshold is the window "up to threshold_sec late, any early departure
    # on time", which compute_on_time reads by its own rule.
    window, live = (
        (on_time_window(), None)
        if threshold_sec is None
        else ((None, threshold_sec), not threshold_aggregates_serve(ctx, threshold_sec))
    )
    definition = await _report_stamp(
        "on_time", ctx, conn, agency_id, ch, early_tolerance_sec=window[0], late_tolerance_sec=window[1], live=live
    )
    left_out = await left_out_unless_named(conn, agency_id, ctx)
    rows = await compute_on_time(
        agency_id,
        ctx,
        conn,
        ch=ch,
        threshold_sec=threshold_sec,
        limit=rows_to_fetch(n, left_out),
        sort_order="desc" if best_first else "asc",
    )
    rows, _ = route_list(rows, n, left_out, ())
    if not rows:
        return ToolResult(kind="empty", summary=_summary("on_time_no_data", lang=locale))
    # Display-only annotation (pipeline/stats.py) — does not change
    # compute_on_time's own contract.
    rows = annotate_on_time_pct_confidence(rows)
    key = "on_time_summary" if threshold_min is not None else "on_time_summary_default"
    early_sec, late_sec = on_time_window()
    return ToolResult(
        kind="table",
        summary=_summary(
            key if best_first else f"{key}_worst",
            lang=locale,
            threshold_min=threshold_min,
            early_min=(early_sec or 0) // 60,
            late_min=late_sec // 60,
            count=len(rows),
        ),
        rows=_without_service_slot(rows),
        columns=["route_code", "on_time_pct", "avg_min", "samples", "low_confidence"],
        definition=definition,
    )


async def _tool_route_meta(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    route = args.get("route")
    if not route:
        return ToolResult(kind="empty", summary=_summary("route_arg_required", lang=locale))
    r = await route_info(agency_id, conn, route=str(route))
    if r is None:
        return ToolResult(kind="empty", summary=_summary("route_meta_not_found", lang=locale, route=route))
    dash = _summary("dash", lang=locale)
    pairs = [
        (_summary("meta_label_name", lang=locale), r[1] or dash),
        (
            _summary("meta_label_stops", lang=locale),
            _summary("meta_stops_value", lang=locale, n=r[2]) if r[2] is not None else dash,
        ),
        (_summary("meta_label_first", lang=locale), r[3] or dash),
        (_summary("meta_label_last", lang=locale), r[4] or dash),
        (
            _summary("meta_label_trips", lang=locale),
            _summary("meta_trips_value", lang=locale, n=r[5]) if r[5] is not None else dash,
        ),
    ]
    return ToolResult(
        kind="kv",
        summary=_summary("route_meta_summary", lang=locale, route=route),
        pairs=pairs,
    )


async def _tool_route_stop_patterns(
    args: dict,
    ctx: RangeCtx,
    conn,
    agency_id: int,
    locale: str,
    ch=None,
) -> ToolResult:
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route
    try:
        rows = await query_stop_patterns(agency_id, ctx, conn, ch, route=str(route))
    except PatternWindowTooLarge:
        return ToolResult(kind="empty", summary=_summary("stop_patterns_large", lang=locale))
    if not rows:
        return ToolResult(kind="empty", summary=_summary("stop_patterns_empty", lang=locale))
    return ToolResult(
        kind="table", summary=_summary("stop_patterns", lang=locale, route=route), columns=PATTERN_COLUMNS, rows=rows
    )


async def _tool_segment_hotspots(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route
    rows = await segment_hotspots(agency_id, ctx, conn, ch, route=str(route))
    if not rows:
        return ToolResult(kind="empty", summary=_summary("segment_hotspots_no_data", lang=locale, route=route))
    return ToolResult(
        kind="table",
        summary=_summary("segment_hotspots_summary", lang=locale, route=route),
        rows=[
            [stop_sequence, stop_name if stop_name is not None else unnamed_stop_name(stop_sequence, locale), *rest]
            for stop_sequence, stop_name, *rest in rows
        ],
        columns=["stop_sequence", "stop_name", "avg_min", "samples"],
    )


async def _tool_time_pattern(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route
    rows = await route_hour_dow_pattern(agency_id, conn, route=str(route))
    if not rows:
        return ToolResult(kind="empty", summary=_summary("time_pattern_no_data", lang=locale, route=route))
    rendered = [[dow_label(r[0], lang=locale), r[1], r[2], r[3]] for r in rows]
    return ToolResult(
        kind="table",
        summary=_summary("time_pattern_summary", lang=locale, route=route),
        rows=rendered,
        columns=["dow", "hour", "avg_min", "samples"],
    )


async def _tool_schedule_realism(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    """Running time per timetable segment and time band
    (`pipeline.reports.segment_runtime`, read from analyze's aggregate) when
    the agency's feed is confirmed to send arrivals and the route has a
    segment in range; otherwise the dep_delay-only `schedule_realism_segments`
    view, which works for every ingest strategy but can't distinguish
    deliberate timetable slack from delay that started upstream (see that
    function's own docstring).
    """
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route

    definition = await _report_stamp("segment_runtime", ctx, conn, agency_id, ch)
    fit = await compute_segment_runtime(agency_id, ctx, conn, route=str(route))
    # A segment with no observed run in range has no figure to show.
    segments = [seg for seg in fit["segments"] if seg["samples"]]
    if fit["available"] and segments:
        summary = _summary("schedule_realism_padding_summary", lang=locale, route=route)
        if fit["static_version_id"] is not None:
            summary += _summary(
                "schedule_realism_timetable_suffix", lang=locale, version=fit["static_version_id"], days=fit["days"]
            )
        if fit["terminus_early_rate"] is not None:
            summary += _summary(
                "schedule_realism_terminus_suffix",
                lang=locale,
                pct=round(fit["terminus_early_rate"] * 100),
                n=fit["terminus_arrivals"],
            )
        summary += _summary("schedule_realism_feed_estimate", lang=locale)
        return ToolResult(
            kind="table",
            summary=summary,
            rows=[_segment_row(seg) for seg in segments],
            columns=[
                "from_stop",
                "to_stop",
                "time_band",
                "scheduled_run_min",
                "actual_run_p50_min",
                "actual_run_p85_min",
                "samples",
                "padding_min",
                "time_adjustment_rate",
            ],
            definition=None if definition is None else definition.read_under(fit["static_version_id"]),
        )

    rows = await schedule_realism_segments(agency_id, ctx, conn, ch, route=str(route))
    if not rows:
        return ToolResult(kind="empty", summary=_summary("schedule_realism_no_data", lang=locale, route=route))
    return ToolResult(
        kind="table",
        summary=_summary("schedule_realism_summary", lang=locale, route=route),
        rows=[list(r) for r in rows],
        columns=["stop_sequence", "next_stop_sequence", "avg_added_min", "samples"],
    )


def _minutes(seconds: float | None) -> float | None:
    return float(_round2(seconds / 60.0)) if seconds is not None else None


def _segment_row(seg: dict) -> list:
    """One segment's table row; its band is written as the clock range it covers."""
    band = seg["time_band"]
    return [
        seg["from_stop_name"] or seg["from_stop_id"],
        seg["to_stop_name"] or seg["to_stop_id"],
        "–".join(TIME_BAND_RANGES[band]) if band is not None else None,
        _minutes(seg["scheduled_run_sec"]),
        _minutes(seg["run_p50_sec"]),
        _minutes(seg["run_p85_sec"]),
        seg["samples"],
        _minutes(seg["padding_sec"]),
        float(_round2(seg["hold_rate"])) if seg["hold_rate"] is not None else None,
    ]


async def _tool_trend_shift(args: dict, ctx: RangeCtx, conn, agency_id: int, locale: str, ch=None) -> ToolResult:
    route = await _require_registered_route(args, conn, agency_id, locale, ch=ch)
    if isinstance(route, ToolResult):
        return route
    result = await route_trend_shift(agency_id, ctx, conn, ch, route=str(route))
    if result is None:
        return ToolResult(kind="empty", summary=_summary("trend_shift_no_data", lang=locale, route=route))
    return ToolResult(
        kind="kv",
        summary=_summary("trend_shift_summary", lang=locale, route=route),
        pairs=[
            (_summary("trend_shift_first_half", lang=locale), f"{result['first_half_avg_min']:.2f}"),
            (_summary("trend_shift_second_half", lang=locale), f"{result['second_half_avg_min']:.2f}"),
            (_summary("trend_shift_delta", lang=locale), f"{result['delta_min']:+.2f}"),
            (
                _summary("trend_shift_days", lang=locale),
                _summary("trend_shift_days_value", lang=locale, n=result["days"]),
            ),
        ],
    )


_HANDLERS = {
    "route_stats": _tool_route_stats,
    "top_n": _tool_top_n,
    "compare_segments": _tool_compare_segments,
    "time_series": _tool_time_series,
    "on_time_rate": _tool_on_time_rate,
    "route_meta": _tool_route_meta,
    "segment_hotspots": _tool_segment_hotspots,
    # Notebook cards only;
    # deliberately absent from TOOLS so the LLM never selects it on its own.
    "route_stop_patterns": _tool_route_stop_patterns,
    "time_pattern": _tool_time_pattern,
    "schedule_realism": _tool_schedule_realism,
    "trend_shift": _tool_trend_shift,
}

# Same identity-preserving pattern as TOOLS above: mutate the existing
# dict so callers holding a pre-merge reference still see the meta
# handlers without re-importing.
_HANDLERS.update(META_HANDLERS)


# Free-text arguments matched against stored route and stop names. dispatch
# NFKC-folds them as router.match_rules folds the question, so "１０２１" or
# "Ａ１" reaches the resolvers and the SQL as "1021" or "A1".
_FREE_TEXT_ARGS = frozenset({"route", "filter_substring"})


def _fold_free_text_args(arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        k: unicodedata.normalize("NFKC", v) if k in _FREE_TEXT_ARGS and isinstance(v, str) else v
        for k, v in arguments.items()
    }


# Card-alias tools sent by the frontend map to canonical handler names, so
# the short card names (on_time / trend / cmp_service) dispatch live.
_TOOL_ALIASES: dict[str, str] = {
    "on_time": "on_time_rate",
    "trend": "time_series",
    "cmp_service": "compare_segments",
}


def canonical_tool_name(tool_name: str) -> str | None:
    """The handler name a client-supplied *tool_name* dispatches to, or None
    when no handler answers to it. Lets a caller record a tool without
    storing arbitrary client text or splitting one tool across its aliases."""
    resolved = _TOOL_ALIASES.get(tool_name, tool_name)
    return resolved if resolved in _HANDLERS else None


async def dispatch(
    tool_name: str,
    arguments: dict[str, Any],
    ctx: RangeCtx,
    conn,
    agency_id: int,
    locale: str = "ja",
    ch=None,
) -> ToolResult:
    """Run the named tool. Unknown tool → empty ToolResult with explanation.

    Tool args may include ``days_back``/``from``/``to`` to override the UI
    range; ``_apply_date_overrides`` produces a derived ctx that all handlers
    consume. The original UI ctx is otherwise preserved (DOW / time_band /
    routes / service still apply, the service resolved to the agency's own
    timetable days by :func:`api.range.resolve_service_dates`). ``locale`` selects the language for the
    human-readable ``summary`` field on the returned :class:`ToolResult`.

    ``ch`` is the ClickHouse client for handlers that read the live
    `updates` table — ``route_stats``/``describe_data``'s
    ClickHouse-backed kinds. Defaults to ``None`` so callers/tests that never
    exercise those specific paths don't need to construct a client; real
    request-serving callers always pass the real one.
    """
    tool_name = _TOOL_ALIASES.get(tool_name, tool_name)

    # Validated against the allowlist BEFORE any perf label is created from
    # it — tool_name can be arbitrary client-supplied text (see
    # api/routers/conversations.py's builder-direct dispatch path), and
    # perf._stats is an unbounded, never-evicted process-global dict keyed by
    # label. Checking after entering perf.timed_block would let repeated
    # bogus tool names grow it without limit.
    handler = _HANDLERS.get(tool_name)
    if handler is None:
        return ToolResult(kind="empty", summary=_summary("unsupported_tool", lang=locale, name=tool_name))

    async with perf.timed_block(f"ask.tool.{tool_name}"):
        # Card templates use "route_code" as the arg name (matches the param
        # definition), but all handlers read "route".  Normalise before dispatch.
        # "k" → "n" remapping is intentionally NOT done here — handlers accept both.
        if "route_code" in arguments and "route" not in arguments:
            raw_rc = arguments["route_code"]
            arguments = {k: v for k, v in arguments.items() if k != "route_code"}
            arguments = {"route": raw_rc, **arguments}
        arguments = _fold_free_text_args(arguments)

        from pipeline.query.schema_linker import resolve_route

        if tool_name in {
            "route_stats",
            "compare_segments",
            "route_meta",
            "time_series",
            "segment_hotspots",
            "route_stop_patterns",
            "time_pattern",
            "schedule_realism",
            "trend_shift",
        }:
            raw_route = arguments.get("route")
            if raw_route:
                resolution = await resolve_route(str(raw_route), conn, agency_id)
                if resolution.route_code is not None:
                    arguments = {**arguments, "route": resolution.route_code}
                elif resolution.candidates:
                    cand_txt = " / ".join(
                        _summary("did_you_mean_candidate", lang=locale, code=code, name=name)
                        for code, name in resolution.candidates[:5]
                    )
                    return ToolResult(
                        kind="empty",
                        summary=_summary(
                            "route_did_you_mean",
                            lang=locale,
                            raw=raw_route,
                            candidates=cand_txt,
                        ),
                    )

        # Resolved after the date overrides, which rebuild the ctx for their
        # own window; every handler then reads the scope's service filter as
        # the agency's own timetable days.
        effective_ctx = await resolve_service_dates(_apply_date_overrides(ctx, arguments), conn, agency_id)
        try:
            return await retained_reads.checked(
                lambda: handler(arguments, effective_ctx, conn, agency_id, locale, ch=ch), conn
            )
        except RangeNotRetained as exc:
            return ToolResult(
                kind="empty", summary=_summary("range_not_retained", lang=locale, floor=exc.floor.isoformat())
            )


# Rendering — the assistant bubble's text body


def render_tool_result(result: ToolResult, locale: str = "ja") -> str:
    """Compact locale-aware text rendering of a :class:`ToolResult`."""
    if result.kind == "empty" or result.kind == "text":
        return result.summary

    lines = [f"【{result.summary}】"]

    if result.kind == "table":
        for i, row in enumerate(result.rows[:30], 1):
            cells = [str(c) if c is not None else "—" for c in row]
            lines.append(f"{i}. " + " / ".join(cells))
        if len(result.rows) > 30:
            lines.append(_summary("more_rows", lang=locale, n=len(result.rows) - 30))
        return "\n".join(lines)

    if result.kind == "series":
        for d in result.series[:30]:
            top = d.get("top_offenders") or []
            top_txt = ""
            if top:
                routes = ", ".join(_summary("route_prefix", lang=locale, route=t["route_code"]) for t in top[:3])
                top_txt = _summary("series_top_offenders", lang=locale, routes=routes)
            lines.append(
                _summary(
                    "series_line",
                    lang=locale,
                    date=d["date"],
                    avg=d.get("avg_min", 0),
                    samples=d.get("samples", 0),
                    top=top_txt,
                )
            )
        return "\n".join(lines)

    if result.kind == "kv":
        for k, v in result.pairs:
            lines.append(f"{k}: {v}")
        return "\n".join(lines)

    return result.summary
