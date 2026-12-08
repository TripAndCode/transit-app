"""An experiment's comparison (pipeline.reports.experiments) laid out for a
workbook: each route over each period, the treated-minus-control
differences, the hub's gap time, each operator's definitions, and the
comparability rule, in Japanese or English.

Everything is read from the experiment's JSON response
(``api.routers.experiments.ExperimentResponse`` dumped in JSON mode by
alias), so the workbook and the screen state the same figures. A figure is a
number or None; None is unknown or withheld, which a file writes as an empty
cell, never as 0. A withheld figure or difference carries its reason in
words beside it, never a number.

On-time share, mean delay and the service-delivered share rest on each
operator's feed, so no difference of them is drawn across operators; the
differences sheet says so on every such row, and the comparability sheet
states the rule.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.columns import Column, FieldFn, Layout, columns_table, default_layout
from pipeline.reports.council_layout import Cell, Sheet, Table, Trusted, definitions_sheet, jst_text
from pipeline.reports.definition import DefinitionMeta, preset_name

_LABELS: dict[tuple[str, str], str] = {
    ("title", "ja"): "実証運行の評価",
    ("title", "en"): "Pilot evaluation",
    ("document", "ja"): "資料",
    ("document", "en"): "Document",
    ("experiment", "ja"): "実証運行",
    ("experiment", "en"): "Pilot",
    ("experiment_period", "ja"): "実証期間",
    ("experiment_period", "en"): "Pilot period",
    ("range", "ja"): "{first} 〜 {last}",
    ("range", "en"): "{first} to {last}",
    ("preset", "ja"): "定時の定義",
    ("preset", "en"): "On-time definition",
    ("gap_band", "ja"): "運行空白時間の時間帯",
    ("gap_band", "en"): "Gap-time hours",
    ("gap_band_value", "ja"): "{from_hour}:00〜{to_hour}:00、{minutes}分を超える間隔",
    ("gap_band_value", "en"): "{from_hour}:00 to {to_hour}:00, stretches longer than {minutes} min",
    ("method_version", "ja"): "算出方法",
    ("method_version", "en"): "Method version",
    ("rendered_at", "ja"): "作成日時",
    ("rendered_at", "en"): "Created",
    ("credit", "ja"): "データ出典",
    ("credit", "en"): "Data source",
    ("sheet_routes", "ja"): "系統",
    ("sheet_routes", "en"): "routes",
    ("sheet_differences", "ja"): "差",
    ("sheet_differences", "en"): "differences",
    ("sheet_hub", "ja"): "結節点",
    ("sheet_hub", "en"): "hub",
    ("sheet_definitions", "ja"): "definitions {agency_id}",
    ("sheet_definitions", "en"): "definitions {agency_id}",
    ("sheet_comparability", "ja"): "比較の条件",
    ("sheet_comparability", "en"): "comparability",
    ("operator", "ja"): "事業者",
    ("operator", "en"): "Operator",
    ("route_code", "ja"): "系統コード",
    ("route_code", "en"): "Route code",
    ("route_name", "ja"): "系統名",
    ("route_name", "en"): "Route name",
    ("role", "ja"): "区分",
    ("role", "en"): "Role",
    ("role_treated", "ja"): "対象",
    ("role_treated", "en"): "treated",
    ("role_control", "ja"): "対照",
    ("role_control", "en"): "control",
    ("period", "ja"): "期間",
    ("period", "en"): "Period",
    ("period_pre", "ja"): "実証前",
    ("period_pre", "en"): "Before",
    ("period_during", "ja"): "実証中",
    ("period_during", "en"): "During",
    ("period_post", "ja"): "実証後",
    ("period_post", "en"): "After",
    ("period_from", "ja"): "期間の初日",
    ("period_from", "en"): "First day",
    ("period_to", "ja"): "集計した最終日",
    ("period_to", "en"): "Last day read",
    ("period_status", "ja"): "期間の状態",
    ("period_status", "en"): "Period status",
    ("status_ok", "ja"): "集計済み",
    ("status_ok", "en"): "read whole",
    ("status_partial", "ja"): "継続中（一部を集計）",
    ("status_partial", "en"): "still running, read in part",
    ("status_not_started", "ja"): "未開始",
    ("status_not_started", "en"): "not started",
    ("period_days", "ja"): "集計日数",
    ("period_days", "en"): "Days read",
    ("observations", "ja"): "観測数",
    ("observations", "en"): "Observations",
    ("days_observed", "ja"): "観測のある日数",
    ("days_observed", "en"): "Days observed",
    ("reason", "ja"): "定時率・平均遅延を示さない理由",
    ("reason", "en"): "Why no on-time or delay figure",
    ("on_time_pct", "ja"): "定時率(%)",
    ("on_time_pct", "en"): "On time (%)",
    ("on_time_ci_low", "ja"): "定時率95%信頼区間下限(%)",
    ("on_time_ci_low", "en"): "On time 95% interval low (%)",
    ("on_time_ci_high", "ja"): "定時率95%信頼区間上限(%)",
    ("on_time_ci_high", "en"): "On time 95% interval high (%)",
    ("on_time_ci_half_width", "ja"): "定時率95%信頼区間の半幅(ポイント)",
    ("on_time_ci_half_width", "en"): "On time 95% interval half-width (points)",
    ("avg_delay_min", "ja"): "平均遅延(分)",
    ("avg_delay_min", "en"): "Mean delay (min)",
    ("avg_delay_ci_low", "ja"): "平均遅延95%信頼区間下限(分)",
    ("avg_delay_ci_low", "en"): "Mean delay 95% interval low (min)",
    ("avg_delay_ci_high", "ja"): "平均遅延95%信頼区間上限(分)",
    ("avg_delay_ci_high", "en"): "Mean delay 95% interval high (min)",
    ("observed_trips", "ja"): "観測した便数",
    ("observed_trips", "en"): "Trips observed",
    ("coverage_planned_trips", "ja"): "カバー率の分母の計画便数",
    ("coverage_planned_trips", "en"): "Planned trips behind the coverage",
    ("coverage_pct", "ja"): "観測カバー率(%)",
    ("coverage_pct", "en"): "Observation coverage (%)",
    ("clamp_pct", "ja"): "異常値の割合(%)",
    ("clamp_pct", "en"): "Implausible readings (%)",
    ("planned_trips", "ja"): "計画便数",
    ("planned_trips", "en"): "Planned trips",
    ("plan_days", "ja"): "計画のある日数",
    ("plan_days", "en"): "Days with a plan",
    ("planned_trips_per_day", "ja"): "計画便数（1日あたり）",
    ("planned_trips_per_day", "en"): "Planned trips per day",
    ("planned_reason", "ja"): "計画便数を示さない理由",
    ("planned_reason", "en"): "Why no planned trips",
    ("service_delivered_pct", "ja"): "運行実施率(%)",
    ("service_delivered_pct", "en"): "Service delivered (%)",
    ("service_delivered_ci_low", "ja"): "運行実施率95%信頼区間下限(%)",
    ("service_delivered_ci_low", "en"): "Service delivered 95% interval low (%)",
    ("service_delivered_ci_high", "ja"): "運行実施率95%信頼区間上限(%)",
    ("service_delivered_ci_high", "en"): "Service delivered 95% interval high (%)",
    ("service_delivered_reason", "ja"): "運行実施率を示さない理由",
    ("service_delivered_reason", "en"): "Why no service-delivered share",
    ("treated_operator", "ja"): "対象系統の事業者",
    ("treated_operator", "en"): "Treated route's operator",
    ("treated_route", "ja"): "対象系統",
    ("treated_route", "en"): "Treated route",
    ("control_operator", "ja"): "対照系統の事業者",
    ("control_operator", "en"): "Control route's operator",
    ("control_route", "ja"): "対照系統",
    ("control_route", "en"): "Control route",
    ("same_operator", "ja"): "同じ事業者",
    ("same_operator", "en"): "Same operator",
    ("yes", "ja"): "はい",
    ("yes", "en"): "yes",
    ("no", "ja"): "いいえ",
    ("no", "en"): "no",
    ("since_pre", "ja"): "{period}−実証前",
    ("since_pre", "en"): "{period} vs before",
    ("figure", "ja"): "指標",
    ("figure", "en"): "Figure",
    ("value", "ja"): "差",
    ("value", "en"): "Difference",
    ("ci_low", "ja"): "95%信頼区間下限",
    ("ci_low", "en"): "95% interval low",
    ("ci_high", "ja"): "95%信頼区間上限",
    ("ci_high", "en"): "95% interval high",
    ("diff_reason", "ja"): "差を示さない理由",
    ("diff_reason", "en"): "Why no difference",
    ("diff_on_time_pp", "ja"): "定時率（ポイント）",
    ("diff_on_time_pp", "en"): "On time (points)",
    ("diff_avg_delay_min", "ja"): "平均遅延（分）",
    ("diff_avg_delay_min", "en"): "Mean delay (min)",
    ("diff_service_delivered_pp", "ja"): "運行実施率（ポイント）",
    ("diff_service_delivered_pp", "en"): "Service delivered (points)",
    ("diff_planned_trips_per_day", "ja"): "計画便数（1日あたり）",
    ("diff_planned_trips_per_day", "en"): "Planned trips per day",
    ("why_cross_operator", "ja"): "事業者が異なり、この値は各事業者のフィードにもとづくため差を取りません",
    ("why_cross_operator", "en"): "Different operators, and this figure rests on each operator's feed: not drawn",
    ("why_period_missing", "ja"): "比べる期間がありません",
    ("why_period_missing", "en"): "No period to compare",
    ("why_not_comparable", "ja"): "もとになる4つの値のどれかが比較できないため示しません",
    ("why_not_comparable", "en"): "One of the four figures behind it is withheld",
    ("why_no_interval", "ja"): "区間を求められません（運行日{days}日未満）",
    ("why_no_interval", "en"): "No interval (fewer than {days} service days)",
    ("no_control", "ja"): "対照系統が登録されていないため、差は求めていません。",
    ("no_control", "en"): "No control route is defined, so no difference is drawn.",
    ("hub_place", "ja"): "結節点",
    ("hub_place", "en"): "Hub",
    ("hub_none", "ja"): "この実証運行には結節点が登録されていません。",
    ("hub_none", "en"): "No hub is defined for this pilot.",
    ("hub_lost", "ja"): "結節点の停留所は現在どの地点にも属していません。",
    ("hub_lost", "en"): "The hub's stops are no longer in a place.",
    ("gap_hours", "ja"): "運行空白時間（1日平均・時間）",
    ("gap_hours", "en"): "Gap time (hours a day on average)",
    ("gap_days", "ja"): "日数",
    ("gap_days", "en"): "Days",
    ("unknown_no_timetable", "ja"): "有効な時刻表のない事業者がある日",
    ("unknown_no_timetable", "en"): "Days with an operator without a timetable in force",
    ("unknown_not_built", "ja"): "運行本数の集計が未作成の事業者がある日",
    ("unknown_not_built", "en"): "Days with an operator's supply not yet built",
    ("unknown_unknown_day", "ja"): "曜日区分の代表日を決められない事業者がある日",
    ("unknown_unknown_day", "en"): "Days with an operator whose timetable has no typical day of the day type",
    ("unknown_not_served", "ja"): "時刻表に結節点の停留所が含まれない事業者がある日",
    ("unknown_not_served", "en"): "Days with an operator whose timetable holds none of its hub stops",
    ("gap_note", "ja"): (
        "運行空白時間は、時間帯のうち、結節点の停留所で全事業者の発車が途切れる時間の合計です。"
        "時刻表を読めない事業者がある日は0ではなく不明とし、その期間の値は空欄にします。"
    ),
    ("gap_note", "en"): (
        "Gap time is the time inside the hours without a departure at the hub's stops, every operator together. "
        "An operator whose timetable cannot be read leaves the day unknown, never zero, and the period's figure "
        "blank."
    ),
    ("footnotes", "ja"): "定義と注意（{name}）",
    ("footnotes", "en"): "Definitions and caveats ({name})",
    ("no_definition", "ja"): "集計した期間がないため、定義の記録はありません。",
    ("no_definition", "en"): "No period has been read, so there is no stamp.",
    ("rule_title", "ja"): "比較の条件",
    ("rule_title", "en"): "When figures are compared",
    ("threshold", "ja"): "条件",
    ("threshold", "en"): "Threshold",
    ("threshold_value", "ja"): "値",
    ("threshold_value", "en"): "Value",
    ("min_coverage", "ja"): "観測カバー率の下限(%)",
    ("min_coverage", "en"): "Minimum observation coverage (%)",
    ("max_ci", "ja"): "定時率95%信頼区間の半幅の上限(ポイント)",
    ("max_ci", "en"): "Maximum on-time interval half-width (points)",
    ("max_clamp", "ja"): "異常値の割合の上限(%)",
    ("max_clamp", "en"): "Maximum implausible readings (%)",
    ("min_interval_days", "ja"): "平均遅延の区間に必要な運行日数",
    ("min_interval_days", "en"): "Service days a mean delay's interval needs",
    ("rule_gate", "ja"): (
        "系統と期間ごとに、その系統の便だけで判定します。定時率と平均遅延は、上の条件をすべて満たすときだけ示し、"
        "それ以外は空欄にして最初に満たさない条件を理由に載せます。"
    ),
    ("rule_gate", "en"): (
        "Each route and period is judged on its own trips. On time and mean delay are shown only when every "
        "threshold above passes; otherwise they are blank, with the first check failed as the reason."
    ),
    ("rule_cross_operator", "ja"): (
        "定時率・平均遅延・運行実施率は、各事業者のフィードが伝える予測遅延と運休の報告にもとづきます。"
        "実際の運行とのずれはフィードごとに異なるため、ある事業者の系統の変化から別の事業者の系統の変化を引くことはしません。"
        "計画便数は各事業者が公表する時刻表から数え、フィードを使わないため、事業者をまたいで差を求めます。"
    ),
    ("rule_cross_operator", "en"): (
        "On time, mean delay and service delivered rest on what each operator's feed reports: its predicted "
        "delays and the trips it reports as not run. How far those differ from actual running differs by feed, "
        "so a change on one operator's route is never subtracted from a change on another operator's. Planned "
        "trips are counted from each operator's published timetable without the feed, so their difference is "
        "drawn across operators."
    ),
    ("rule_intervals", "ja"): (
        "区間は95%信頼区間です。割合は便数を標本の大きさとするWilson法、平均遅延は運行日を標本の単位とする方法、"
        "差は4つの値の区間を組み合わせる方法（MOVER法）で求めます。"
    ),
    ("rule_intervals", "en"): (
        "Intervals are 95%: shares by the Wilson method with trips as the sample size, mean delay with service "
        "days as the sampling units, and a difference by combining its four figures' intervals (MOVER)."
    ),
    ("blank_is_unknown", "ja"): "空欄は不明または示さない値で、0ではありません。",
    ("blank_is_unknown", "en"): "A blank cell is a figure that is unknown or withheld, not zero.",
    ("gate_no_data", "ja"): "観測がありません",
    ("gate_no_data", "en"): "No observations",
    ("gate_coverage_unknown", "ja"): "観測カバー率を求められません",
    ("gate_coverage_unknown", "en"): "Observation coverage cannot be measured",
    ("gate_coverage_low", "ja"): "観測カバー率が下限に届きません",
    ("gate_coverage_low", "en"): "Observation coverage under the minimum",
    ("gate_ci_wide", "ja"): "定時率の95%信頼区間が広すぎます",
    ("gate_ci_wide", "en"): "On-time interval too wide",
    ("gate_clamp_high", "ja"): "異常値の割合が上限を超えています",
    ("gate_clamp_high", "en"): "Too many implausible readings",
    ("gate_predicted_basis", "ja"): "フィードの遅延が予測にもとづくため比べません",
    ("gate_predicted_basis", "en"): "The feed's delays are predictions only: not compared",
    ("gate_zero_delay_feed", "ja"): "フィードが遅延0のみを報告しています",
    ("gate_zero_delay_feed", "en"): "The feed reports zero delay only",
    ("gate_route_plan_unknown", "ja"): "系統別の計画がない日があります",
    ("gate_route_plan_unknown", "en"): "The plan is not split by route on every day",
    ("gate_not_started", "ja"): "期間が未開始または未定義です",
    ("gate_not_started", "en"): "The period is not defined or has not started",
    ("plan_no_plan", "ja"): "この期間の計画がありません",
    ("plan_no_plan", "en"): "No timetable plans these days",
    ("plan_route_plan_unknown", "ja"): "系統別の計画がない日があります",
    ("plan_route_plan_unknown", "en"): "The plan is not split by route on every day",
    ("plan_too_few_planned_trips", "ja"): "計画便数が少なすぎます",
    ("plan_too_few_planned_trips", "en"): "Too few planned trips",
    ("plan_too_few_observations", "ja"): "観測数が少なすぎます",
    ("plan_too_few_observations", "en"): "Too few observations",
    ("plan_feed_cannot_report", "ja"): "フィードが運休を報告できません",
    ("plan_feed_cannot_report", "en"): "The feed cannot report trips not run",
    ("plan_feed_unverified", "ja"): "フィードの運休報告が未確認です",
    ("plan_feed_unverified", "en"): "The feed's reporting of trips not run is unverified",
    ("plan_feed_reports_no_cancellations", "ja"): "フィードが運休を一度も報告していません",
    ("plan_feed_reports_no_cancellations", "en"): "The feed has reported no trip not run",
    ("plan_unreadable", "ja"): "計画を読めませんでした",
    ("plan_unreadable", "en"): "The plan could not be read",
    ("plan_zero_delay_feed", "ja"): "フィードが遅延0のみを報告しています",
    ("plan_zero_delay_feed", "en"): "The feed reports zero delay only",
    ("plan_unknown", "ja"): "不明",
    ("plan_unknown", "en"): "Unknown",
}


def label(key: str, locale: str, **values: Any) -> str:
    text = _LABELS[(key, "en" if locale == "en" else "ja")]
    return text.format(**values) if values else text


def _words(prefix: str, code: str | None, locale: str) -> str | None:
    """A reason code in words; a code this table does not know reads as
    unknown rather than failing the export."""
    if code is None:
        return None
    key = (f"{prefix}_{code}", "en" if locale == "en" else "ja")
    return _LABELS[key] if key in _LABELS else label("plan_unknown", locale)


@dataclass(frozen=True)
class RouteRow:
    """One route over one period: its operator, its row of the response, the
    period, and its cell, None when the period is not defined or has not
    started."""

    operator: dict[str, Any]
    route: dict[str, Any]
    period: dict[str, Any]
    cell: dict[str, Any] | None


def _route_name(route: dict[str, Any]) -> str | None:
    names = [n for n in (route["route_short_name"], route["route_long_name"]) if n]
    return " ".join(names) if names else None


def _gate_reason(row: RouteRow, locale: str) -> Cell:
    if row.cell is None:
        return label("gate_not_started", locale)
    reason = row.cell["reason"]
    if reason == "coverage_unknown" and row.cell["planned_reason"] == "route_plan_unknown":
        reason = "route_plan_unknown"
    return _words("gate", reason, locale)


def _figure(name: str) -> FieldFn:
    return lambda row, _loc: None if row.cell is None else row.cell[name]


def _plan_reason(name: str) -> FieldFn:
    def cell(row: RouteRow, locale: str) -> Cell:
        if row.cell is None:
            return label("gate_not_started", locale)
        return _words("plan", row.cell[name], locale)

    return cell


#: Every field an experiment's routes table can name, from one route over one
#: period (:class:`RouteRow`).
FIELDS: dict[str, FieldFn] = {
    "operator": lambda row, _loc: row.operator["agency_name"],
    "route_code": lambda row, _loc: row.route["route_code"],
    "route_name": lambda row, _loc: _route_name(row.route),
    "role": lambda row, loc: label(f"role_{row.route['role']}", loc),
    "period": lambda row, loc: label(f"period_{row.period['key']}", loc),
    "period_from": lambda row, _loc: Trusted(row.period["from"]),
    "period_to": lambda row, _loc: None if row.period["status"] == "not_started" else Trusted(row.period["to"]),
    "period_status": lambda row, loc: label(f"status_{row.period['status']}", loc),
    "period_days": lambda row, _loc: row.period["days"],
    "observations": _figure("samples"),
    "days_observed": _figure("days_observed"),
    "reason": _gate_reason,
    "on_time_pct": _figure("on_time_pct"),
    "on_time_ci_low": _figure("on_time_ci_low"),
    "on_time_ci_high": _figure("on_time_ci_high"),
    "on_time_ci_half_width": _figure("on_time_ci_half_width"),
    "avg_delay_min": _figure("avg_delay_min"),
    "avg_delay_ci_low": _figure("avg_delay_ci_low"),
    "avg_delay_ci_high": _figure("avg_delay_ci_high"),
    "observed_trips": _figure("observed_trips"),
    "coverage_planned_trips": _figure("coverage_planned_trips"),
    "coverage_pct": _figure("coverage_pct"),
    "clamp_pct": _figure("clamp_pct"),
    "planned_trips": _figure("planned_trips"),
    "plan_days": _figure("plan_days"),
    "planned_trips_per_day": _figure("planned_trips_per_day"),
    "planned_reason": _plan_reason("planned_reason"),
    "service_delivered_pct": _figure("service_delivered_pct"),
    "service_delivered_ci_low": _figure("service_delivered_ci_low"),
    "service_delivered_ci_high": _figure("service_delivered_ci_high"),
    "service_delivered_reason": _plan_reason("service_delivered_reason"),
}

#: The routes table's own columns: every figure the screen shows, its
#: interval and its reason.
DEFAULT_LAYOUT: Layout = default_layout(
    "experiment", (Column(key, label(key, "ja"), label(key, "en")) for key in FIELDS)
)


@dataclass(frozen=True)
class ExperimentDocument:
    header: list[tuple[str, Cell]]
    sheets: list[Sheet]
    file_stem: str


def _differences(response: dict[str, Any], locale: str) -> Sheet:
    names = {o["agency_id"]: o["agency_name"] for o in response["operators"]}
    days = response["min_interval_days"]
    rows: list[list[Cell]] = []
    for pair in response["pairs"]:
        treated, control = pair["treated"], pair["control"]
        lead: list[Cell] = [
            names.get(treated["agency_id"]),
            treated["route_code"],
            names.get(control["agency_id"]),
            control["route_code"],
            label("yes" if pair["same_operator"] else "no", locale),
        ]
        for period, figures in pair["differences"].items():
            since = label("since_pre", locale, period=label(f"period_{period}", locale))
            for figure, diff in figures.items():
                reason = diff["reason"]
                why = None if reason is None else label(f"why_{reason}", locale, days=days)
                rows.append(
                    [
                        *lead,
                        since,
                        label(f"diff_{figure}", locale),
                        diff["value"],
                        diff["ci_low"],
                        diff["ci_high"],
                        why,
                    ]
                )
    header = [
        label(key, locale)
        for key in (
            "treated_operator",
            "treated_route",
            "control_operator",
            "control_route",
            "same_operator",
            "period",
            "figure",
            "value",
            "ci_low",
            "ci_high",
            "diff_reason",
        )
    ]
    notes = [label("blank_is_unknown", locale), label("rule_cross_operator", locale)]
    blocks: list[Table | list[str]] = [Table(header, rows, notes=notes)]
    if not response["pairs"]:
        blocks.insert(0, [label("no_control", locale)])
    return Sheet(label("sheet_differences", locale), blocks)


def _hub(response: dict[str, Any], locale: str) -> Sheet:
    hub = response["hub"]
    name = label("sheet_hub", locale)
    if hub is None:
        return Sheet(name, [[label("hub_none", locale)]])
    reasons = ("no_timetable", "not_built", "unknown_day", "not_served")
    rows: list[list[Cell]] = []
    for period in response["periods"]:
        cell = hub["cells"].get(period["key"])
        figures: list[Cell] = (
            [None, None, *([None] * len(reasons))]
            if cell is None
            # A reason the period's days never met is absent: no day, not unknown.
            else [cell["gap_hours_per_day"], cell["days"], *(cell["unknown_days"].get(r, 0) for r in reasons)]
        )
        rows.append([label(f"period_{period['key']}", locale), *figures])
    header = [
        label("period", locale),
        label("gap_hours", locale),
        label("gap_days", locale),
        *(label(f"unknown_{r}", locale) for r in reasons),
    ]
    lead: list[str] = [f"{label('hub_place', locale)}: {hub['name'] or ''}".rstrip(": ")]
    if hub["place_id"] is None:
        lead.append(label("hub_lost", locale))
    notes = [
        label(
            "gap_band_value",
            locale,
            from_hour=response["from_hour"],
            to_hour=response["to_hour"],
            minutes=response["gap_threshold_min"],
        ),
        label("gap_note", locale),
        label("blank_is_unknown", locale),
    ]
    return Sheet(name, [lead, Table(header, rows, notes=notes)])


def _definitions(operator: dict[str, Any], locale: str) -> Sheet:
    name = label("sheet_definitions", locale, agency_id=operator["agency_id"])
    footnotes = [label("footnotes", locale, name=operator["agency_name"]), *operator["footnotes"]]
    if operator["definition"] is None:
        return Sheet(name, [footnotes, [label("no_definition", locale)]])
    sheet = definitions_sheet(DefinitionMeta.model_validate(operator["definition"]), locale)
    return Sheet(name, [footnotes, *sheet.blocks])


def _comparability(response: dict[str, Any], locale: str) -> Sheet:
    limits = response["comparability"]
    rows: list[list[Cell]] = [
        [label("min_coverage", locale), limits["min_coverage_pct"]],
        [label("max_ci", locale), limits["max_ci_half_width_pp"]],
        [label("max_clamp", locale), limits["max_clamp_pct"]],
        [label("min_interval_days", locale), response["min_interval_days"]],
    ]
    table = Table([label("threshold", locale), label("threshold_value", locale)], rows, label("rule_title", locale))
    rules = [label("rule_gate", locale), label("rule_cross_operator", locale), label("rule_intervals", locale)]
    return Sheet(label("sheet_comparability", locale), [table, rules])


def experiment_document(
    response: dict[str, Any],
    *,
    credits: Sequence[str],
    rendered_at: str,
    locale: str,
    layout: Layout = DEFAULT_LAYOUT,
) -> ExperimentDocument:
    """The experiment *response* (its JSON response by alias) laid out in
    *locale* in *layout*'s columns, crediting every operator's source."""
    locale = "en" if locale == "en" else "ja"
    header: list[tuple[str, Cell]] = [
        (label("document", locale), label("title", locale)),
        (label("experiment", locale), response["name"]),
        (
            label("experiment_period", locale),
            label("range", locale, first=response["start_date"], last=response["end_date"]),
        ),
    ]
    header += [
        (
            label(f"period_{p['key']}", locale),
            label("status_not_started", locale)
            if p["status"] == "not_started"
            else label("range", locale, first=p["from"], last=p["to"]),
        )
        for p in response["periods"]
    ]
    header += [
        (label("preset", locale), preset_name(response["preset"], locale) or response["preset"]),
        (
            label("gap_band", locale),
            label(
                "gap_band_value",
                locale,
                from_hour=response["from_hour"],
                to_hour=response["to_hour"],
                minutes=response["gap_threshold_min"],
            ),
        ),
        (label("method_version", locale), Trusted(METHOD_VERSION)),
        (label("rendered_at", locale), jst_text(rendered_at)),
    ]
    header += [(label("credit", locale), credit) for credit in credits]
    header += layout.header_rows(locale)

    rows = [
        RouteRow(operator, route, period, route["cells"].get(period["key"]))
        for operator in response["operators"]
        for route in operator["routes"]
        for period in response["periods"]
    ]
    notes = [label("blank_is_unknown", locale), label("rule_gate", locale), *layout.notes(locale)]
    routes = columns_table(layout, FIELDS, rows, locale, notes=notes)
    sheets = [
        Sheet(label("sheet_routes", locale), [routes]),
        _differences(response, locale),
        _hub(response, locale),
        *(_definitions(o, locale) for o in response["operators"]),
        _comparability(response, locale),
    ]
    return ExperimentDocument(
        header=header,
        sheets=sheets,
        file_stem=layout.stem(f"experiment_{response['id']}_{response['preset']}"),
    )
