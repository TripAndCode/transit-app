"""Render report query-result tuples into locale-appropriate strings.

Consumed by api/routers/reports.py for the /api/{agency_id}/reports/{type}
endpoint's text body. Each ``_fmt_*`` function matches one query_type from
``pipeline.reports.compute_*``; :data:`FORMATTERS` is the dispatch table.

A DOW column renders via ``pipeline.query.labels.dow_label``, which honours
the locale: an ISODOW int (1=Mon..7=Sun) becomes a day name, and the day-type
label compute_dow_ranking puts on its rows ('平日', '土日祝') is translated
for ``en`` callers.

Strings live in :data:`_LOCALES` keyed on ``(template, locale)`` so a new
language only needs to add a column rather than rewriting handler code.
"""

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from pipeline.frontend_locales import locale_block
from pipeline.query.labels import day_group_label, dow_label
from pipeline.reports.annotation_text import annotation_line, kind_label, rule_text
from pipeline.reports.annotations import KIND_ORDER, Annotation, AnnotationKind
from pipeline.reports.comparability import (
    BOARD_ON_TIME_DEFINITION,
    MAX_CI_HALF_WIDTH_PP,
    MAX_CLAMP_PCT,
    MIN_COVERAGE_PCT,
    ci_half_width_as_printed,
    coverage_unknown_why,
    tenth_as_printed,
)
from pipeline.reports.definition import (
    COVERAGE_MISSING_TEXT,
    DefinitionMeta,
    duration_text,
    format_definition_footnotes,
    format_stamp_lines,
)
from pipeline.reports.rankings import _round1, _weighted_avg_min
from pipeline.weather import attribution as weather_attribution

_LOCALES: dict[tuple[str, str], str] = {
    ("no_data", "ja"): "データがありません。期間や系統の絞り込みを見直してください。",
    ("no_data", "en"): "No data available. Try widening the range or clearing route filters.",
    ("ranking_header", "ja"): "【{label}遅延ランキング上位{count}系統】",
    ("ranking_header", "en"): "[{label}Delay ranking — top {count} routes]",
    ("ranking_header_best", "ja"): "【{label}平均遅延の少ない順 上位{count}系統】",
    ("ranking_header_best", "en"): "[{label}Lowest average delay — top {count} routes]",
    ("ranking_row", "ja"): "{rank}位: 系統{route} 平均{avg}分、p50={p50}分、p90={p90}分（{samples}件）",
    ("ranking_row", "en"): (
        "#{rank} route {route} mean {avg} min, p50={p50} min, p90={p90} min ({samples} observations)"
    ),
    ("on_time_header", "ja"): "【{label}定時率ランキング】",
    ("on_time_header", "en"): "[{label}On-time rate ranking]",
    ("on_time_header_worst", "ja"): "【{label}定時率の低い順】",
    ("on_time_header_worst", "en"): "[{label}On-time rate, lowest first]",
    ("on_time_row", "ja"): "{rank}位: 系統{route} 定時率{pct}%、平均{avg}分（{samples}件）",
    ("on_time_row", "en"): "#{rank} route {route} on-time {pct}%, mean {avg} min ({samples} observations)",
    ("worst5_header", "ja"): "【{label}5分超遅延ランキング】",
    ("worst5_header", "en"): "[{label}Ranking of delays over 5 min]",
    ("worst5_row", "ja"): "{rank}位: 系統{route} 5分超 {count}回、平均{avg}分（{samples}件）",
    ("worst5_row", "en"): "#{rank} route {route} over 5 min: {count} times, mean {avg} min ({samples} observations)",
    ("route_table_header", "ja"): "【{label}系統一覧：{basis}】",
    ("route_table_header", "en"): "[{label}Routes, {basis}]",
    ("route_table_by_avg_worst", "ja"): "平均遅延の大きい順",
    ("route_table_by_avg_worst", "en"): "highest average delay first",
    ("route_table_by_avg_best", "ja"): "平均遅延の小さい順",
    ("route_table_by_avg_best", "en"): "lowest average delay first",
    ("route_table_by_on_time_worst", "ja"): "定時率の低い順",
    ("route_table_by_on_time_worst", "en"): "lowest on-time rate first",
    ("route_table_by_on_time_best", "ja"): "定時率の高い順",
    ("route_table_by_on_time_best", "en"): "highest on-time rate first",
    ("route_table_by_late5_share_worst", "ja"): "5分超の割合が高い順",
    ("route_table_by_late5_share_worst", "en"): "highest share over 5 min first",
    ("route_table_by_late5_share_best", "ja"): "5分超の割合が低い順",
    ("route_table_by_late5_share_best", "en"): "lowest share over 5 min first",
    ("route_table_by_late5_count_worst", "ja"): "5分超の件数が多い順",
    ("route_table_by_late5_count_worst", "en"): "most departures over 5 min first",
    ("route_table_by_late5_count_best", "ja"): "5分超の件数が少ない順",
    ("route_table_by_late5_count_best", "en"): "fewest departures over 5 min first",
    ("route_table_row", "ja"): (
        "{rank}位: 系統{route} 平均{avg}分、定時率{pct}%、{early_sec}を超える早発{early}%、"
        "5分超{share}%（{count}件）、観測{samples}件"
    ),
    ("route_table_row", "en"): (
        "#{rank} route {route} mean {avg} min, on-time {pct}%, more than {early_sec} early {early}%, "
        "over 5 min {share}% ({count}), {samples} observations"
    ),
    ("dow_header_weekend", "ja"): "【{label}土日祝遅延ランキング】",
    ("dow_header_weekend", "en"): "[{label}Weekend/holiday delay ranking]",
    ("dow_header_weekday", "ja"): "【{label}平日遅延ランキング】",
    ("dow_header_weekday", "en"): "[{label}Weekday delay ranking]",
    ("dow_row", "ja"): "{rank}位: 系統{route} {dow_label}：平均{avg}分（{samples}件）",
    ("dow_row", "en"): "#{rank} route {route} {dow_label}: mean {avg} min ({samples} observations)",
    ("compare_header", "ja"): "【平日・土日祝 遅延差ランキング】",
    ("compare_header", "en"): "[Weekday vs weekend/holiday delay-delta ranking]",
    ("compare_row", "ja"): "{rank}位: 系統{route} 平日{weekday}分 / 土日祝{weekend}分（差：{delta}分、{direction}）",
    ("compare_row", "en"): (
        "#{rank} route {route} weekday {weekday} min / weekend/holiday {weekend} min (Δ {delta} min, {direction})"
    ),
    ("dir_weekend_gt", "ja"): "土日祝>平日",
    ("dir_weekend_gt", "en"): "weekend/holiday>weekday",
    ("dir_weekday_gt", "ja"): "平日>土日祝",
    ("dir_weekday_gt", "en"): "weekday>weekend/holiday",
    ("dir_equal", "ja"): "同程度",
    ("dir_equal", "en"): "similar",
    ("service_suffix", "ja"): "{service}の",
    ("service_suffix", "en"): "{service}: ",
    ("trend_header", "ja"): "【日次トレンド({from_date} 〜 {to_date})】\n平均: {avg:.2f}分 / 観測日数: {days}日",
    ("trend_header", "en"): "[Daily trend ({from_date} to {to_date})]\nmean: {avg:.2f} min / observed days: {days}",
    ("trend_empty", "ja"): "選択した期間にデータがありません。",
    ("trend_empty", "en"): "No data in the selected period.",
    ("dwell_run_header", "ja"): "【滞留・走行時間の内訳】",
    ("dwell_run_header", "en"): "[Dwell/running time decomposition]",
    ("dwell_run_row", "ja"): (
        "{rank}位: 系統{route} 滞留平均{dwell}分（{dwell_samples}件）、走行平均{run}分（{run_samples}件）"
    ),
    ("dwell_run_row", "en"): (
        "#{rank} route {route} dwell avg {dwell} min ({dwell_samples} observations), "
        "running avg {run} min ({run_samples} observations)"
    ),
    ("dwell_run_feed_unsupported", "ja"): (
        "この事業者のフィードからは到着時刻を取り込めないため、滞留・走行時間の内訳は表示できません。"
    ),
    ("dwell_run_feed_unsupported", "en"): (
        "Arrival times can't be taken from this agency's feed, so the dwell/running time breakdown can't be shown."
    ),
    ("dwell_run_probe_refuted", "ja"): (
        "最終確認（{last_checked}）で、この事業者のフィードが内訳に必要な項目を送っていないと分かったため、"
        "滞留・走行時間の内訳は表示していません。"
    ),
    ("dwell_run_probe_refuted", "en"): (
        "The last check ({last_checked}) found that this agency's feed doesn't send the fields the breakdown "
        "needs, so the dwell/running time breakdown isn't shown."
    ),
    ("dwell_run_probe_expired", "ja"): (
        "到着時刻データの確認期限が切れているため、再確認が済むまで滞留・走行時間の内訳は表示していません"
        "（最終確認：{last_checked}）。"
    ),
    ("dwell_run_probe_expired", "en"): (
        "The check of this feed's arrival-time data has expired, so the dwell/running time breakdown isn't "
        "shown until it is re-checked (last checked {last_checked})."
    ),
    ("dwell_run_no_paired_samples", "ja"): "この期間には、滞留・走行の時間を計算できる観測がありません。",
    ("dwell_run_no_paired_samples", "en"): (
        "There are no observations in this period from which dwell or running time can be calculated."
    ),
    ("dwell_run_never_probed", "ja"): (
        "この事業者のフィードが到着時刻を送っているかをまだ確認していないため、滞留・走行時間の内訳は表示していません。"
    ),
    ("dwell_run_never_probed", "en"): (
        "Whether this agency's feed sends arrival times hasn't been checked yet, so the dwell/running time "
        "breakdown isn't shown."
    ),
    ("dwell_run_time_band_unsupported", "ja"): "時間帯フィルタが指定された滞留・走行時間の内訳には対応していません。",
    ("dwell_run_time_band_unsupported", "en"): "This decomposition doesn't support a time-band filter yet.",
    ("council_header", "ja"): "【協議会向け報告（{agency}、{from_date} 〜 {to_date}）】",
    ("council_header", "en"): "[Council report ({agency}, {from_date} to {to_date})]",
    ("council_headline", "ja"): "定時率 {on_time}%{early}、平均遅延 {avg}分（観測数 {samples}件・停留所単位）",
    ("council_headline", "en"): (
        "On-time rate {on_time}%{early}, mean delay {avg} min ({samples} stop-level observations)"
    ),
    ("council_headline_early", "ja"): "、早発率 {early}%（{early_sec}を超える早発）",
    ("council_headline_early", "en"): ", early departures {early}% (more than {early_sec} early)",
    ("council_headline_delivered", "ja"): "、運行率 {delivered}%",
    ("council_headline_delivered", "en"): ", service delivered {delivered}%",
    ("council_headline_delivered_agency_wide", "ja"): "、運行率 {delivered}%（事業者全体）",
    ("council_headline_delivered_agency_wide", "en"): ", service delivered {delivered}% (whole agency)",
    ("council_planned_coverage_caveat", "ja"): (
        "計画便数・運行便数・運行率は、時刻表に計画がある{covered}/{window}日分だけを数えています。"
    ),
    ("council_planned_coverage_caveat", "en"): (
        "Planned and executed trips and Service delivered % count only the {covered}/{window} days a timetable plans."
    ),
    ("council_agency_wide_caveat", "ja"): (
        "計画便数・運行便数・運行率・データ品質と他事業者との比較は、系統・曜日・ダイヤ・時間帯の絞り込みによらず、"
        "この期間の事業者全体の値です。"
    ),
    ("council_agency_wide_caveat", "en"): (
        "Planned and executed trips, Service delivered %, data quality and the comparison with other operators "
        "cover the whole agency for the period; the route, day, service and time-band filters apply to the "
        "on-time figures only."
    ),
    ("council_stale_caveat", "ja"): "集計が最新の完了日に追いついていない可能性があります（集計遅延）。",
    ("council_stale_caveat", "en"): "Aggregates may lag the most recently completed day (processing delay).",
    ("council_quality_caveat", "ja"): "データ品質: 受信データの{clamp_pct}%が異常値として除外されています。",
    ("council_quality_caveat", "en"): "Data quality: {clamp_pct}% of readings were excluded as implausible.",
    ("council_quality_unavailable", "ja"): "データ品質: 評価不能（この期間の受信データがありません）。",
    ("council_quality_unavailable", "en"): "Data quality: not available (no readings in this period).",
    # A missing service-delivered rate gives its reason in the words the
    # agencies board shows beside its own (frontend network.delivered_missing),
    # one per pipeline.reports.service_delivered.DeliveredMissing value.
    ("council_delivered_missing", "ja"): "運行率：—（{reason}）",
    ("council_delivered_missing", "en"): "Service delivered %: — ({reason})",
    ("council_delivered_missing_no_plan", "ja"): "期間に時刻表の計画なし",
    ("council_delivered_missing_no_plan", "en"): "no timetable plans this period",
    ("council_delivered_missing_feed_cannot_report", "ja"): "この配信形式は運休を伝えられません",
    ("council_delivered_missing_feed_cannot_report", "en"): "this feed format cannot report cancellations",
    ("council_delivered_missing_feed_unverified", "ja"): "配信が運休を伝えるか未確認",
    ("council_delivered_missing_feed_unverified", "en"): "the feed is not yet checked for cancellations",
    ("council_delivered_missing_feed_reports_no_cancellations", "ja"): "この配信は運休を伝えていません",
    ("council_delivered_missing_feed_reports_no_cancellations", "en"): "this feed doesn't report cancellations",
    ("council_delivered_missing_unreadable", "ja"): "計画を読み込めませんでした",
    ("council_delivered_missing_unreadable", "en"): "the plan could not be read",
    # Whether the agencies board would rank this agency
    # (pipeline.reports.comparability). A reason is given in the words the
    # board shows beside an unranked agency (frontend network.unranked_reason
    # and network.coverage_unknown_why), one per ComparableReason value.
    ("council_comparable", "ja"): (
        "他事業者との比較: 比較の条件を満たします（観測カバー率 {coverage}%、定時率の95%信頼区間 {low}–{high}%）"
    ),
    ("council_comparable", "en"): (
        "Comparison with other operators: meets the conditions for a comparison "
        "(observation coverage {coverage}%, on-time % 95% interval {low}–{high}%)"
    ),
    ("council_not_comparable", "ja"): (
        "他事業者との比較: 条件を満たしません。{reason}。この事業者の数字を他事業者と順位付けて比べないでください。"
    ),
    ("council_not_comparable", "en"): (
        "Comparison with other operators: does not meet the conditions. {reason}. "
        "Do not rank this operator's figures against other operators'."
    ),
    ("council_comparison_definition", "ja"): (
        "他事業者との比較は、ここで指定した定時の幅ではなく、どの事業者にも共通の定時の定義で判定しています。"
    ),
    ("council_comparison_definition", "en"): (
        "The comparison with other operators judges every operator by one shared on-time definition, "
        "not the tolerance chosen here."
    ),
    ("council_not_comparable_no_data", "ja"): "期間内の観測なし",
    ("council_not_comparable_no_data", "en"): "No observations in the period",
    ("council_not_comparable_coverage_unknown", "ja"): "観測カバー率を測れません（{why}）",
    ("council_not_comparable_coverage_unknown", "en"): "Observation coverage can't be measured ({why})",
    ("council_not_comparable_coverage_low", "ja"): "観測カバー率 {pct}%（{min}%未満）",
    ("council_not_comparable_coverage_low", "en"): "Observation coverage {pct}% (below {min}%)",
    ("council_not_comparable_ci_wide", "ja"): "定時率の95%信頼区間 ±{half}ポイント（±{max}ポイント超）",
    ("council_not_comparable_ci_wide", "en"): "On-time % interval ±{half} points (wider than ±{max})",
    ("council_not_comparable_clamp_high", "ja"): "異常値 {pct}%（{max}%超）",
    ("council_not_comparable_clamp_high", "en"): "Implausible readings {pct}% (above {max}%)",
    ("council_not_comparable_predicted_basis", "ja"): (
        "値はフィードの予測遅延（観測した通過時刻とのずれが事業者ごとに異なる）"
    ),
    ("council_not_comparable_predicted_basis", "en"): (
        "Figures are the feed's predicted delays, which differ from observed passing times "
        "by a different amount for each feed"
    ),
    # The stamp's words for the same reasons, so a verdict and a footnote read alike.
    **{
        (f"council_coverage_unknown_{why}", locale): text
        for (why, locale), text in COVERAGE_MISSING_TEXT.items()
        if why != "no_data"
    },
    # The council report's corridor section (pipeline.reports.corridors.council_corridors).
    ("council_corridors_header", "ja"): "【この事業者が走る路線軸（時刻表は{date}に有効なもの、代表日）】",
    (
        "council_corridors_header",
        "en",
    ): "[Corridors this operator runs along (timetables in force on {date}, typical days)]",
    ("council_corridors_unavailable", "ja"): "路線軸を読み込めませんでした。",
    ("council_corridors_unavailable", "en"): "The corridors could not be read.",
    (
        "council_corridors_none",
        "ja",
    ): "この事業者が走る路線軸（隣り合う{k}か所以上の停留所に続けて停まる）はありません。",
    ("council_corridors_none", "en"): (
        "This operator runs along no corridor (calling at {k} or more of its neighbouring places in a row)."
    ),
    ("council_corridor_title", "ja"): "{name}：{places}",
    ("council_corridor_title", "en"): "{name}: {places}",
    ("council_corridor_arrow", "ja"): " → ",
    ("council_corridor_arrow", "en"): " → ",
    ("council_corridor_unresolved", "ja"): "（見つからなくなった停留所）",
    ("council_corridor_unresolved", "en"): "(a place that can no longer be found)",
    ("council_corridor_broken", "ja"): (
        "この路線軸は、見つからなくなった停留所か、前の地点と同じ場所になった停留所で途切れています。"
    ),
    ("council_corridor_broken", "en"): (
        "This corridor is broken at a place that can no longer be found or is now the same as an earlier point."
    ),
    ("council_corridor_day_weekday", "ja"): "平日",
    ("council_corridor_day_weekday", "en"): "Weekday",
    ("council_corridor_day_saturday", "ja"): "土曜",
    ("council_corridor_day_saturday", "en"): "Saturday",
    ("council_corridor_day_sunday_holiday", "ja"): "日祝",
    ("council_corridor_day_sunday_holiday", "en"): "Sunday & holiday",
    ("council_corridor_planned", "ja"): "{day}の計画便数：全事業者 {trips}、うちこの事業者 {own}{share}",
    ("council_corridor_planned", "en"): "{day} planned trips: {trips} by all operators, {own} by this operator{share}",
    ("council_corridor_trips", "ja"): "{n}便",
    ("council_corridor_trips", "en"): "{n}",
    ("council_corridor_unknown", "ja"): "不明",
    ("council_corridor_unknown", "en"): "unknown",
    ("council_corridor_share", "ja"): "（{pct}%）",
    ("council_corridor_share", "en"): " ({pct}%)",
    ("council_corridor_not_read", "ja"): "。時刻表を読めない事業者があるため割合は出しません：{operators}",
    (
        "council_corridor_not_read",
        "en",
    ): "; no share is given, since these operators' timetables were not read: {operators}",
    ("council_corridor_operator_status", "ja"): "{name}（{reason}）",
    ("council_corridor_operator_status", "en"): "{name} ({reason})",
    ("council_corridor_status_no_timetable", "ja"): "この日に有効な時刻表がありません",
    ("council_corridor_status_no_timetable", "en"): "no timetable in force on this date",
    ("council_corridor_status_not_built", "ja"): "この時刻表はまだ集計されていません",
    ("council_corridor_status_not_built", "en"): "this timetable has not been computed yet",
    ("council_corridor_status_unknown_day", "ja"): "時刻表からこの曜日区分を判断できません",
    ("council_corridor_status_unknown_day", "en"): "its timetable cannot tell this day type",
    ("council_corridor_status_calendar_missing", "ja"): "時刻表の運行日の情報が保存されていません",
    ("council_corridor_status_calendar_missing", "en"): "no calendar is kept for its timetable",
    ("council_corridor_status_read_failed", "ja"): "時刻表をいま読み込めませんでした",
    ("council_corridor_status_read_failed", "en"): "its timetable could not be read just now",
    ("council_corridor_observed", "ja"): (
        "{place}でのこの事業者の実績：定時率 {pct}%（95%区間 {low}〜{high}%）、平均遅延 {avg}分、"
        "観測 {samples}件、観測カバー率 {coverage}%"
    ),
    ("council_corridor_observed", "en"): (
        "This operator at {place}: on time {pct}% (95% interval {low}–{high}%), mean delay {avg} min, "
        "{samples} departures observed, coverage {coverage}%"
    ),
    ("council_corridor_withheld", "ja"): "{place}でのこの事業者の実績：表示しません（{reason}）、観測 {samples}件",
    (
        "council_corridor_withheld",
        "en",
    ): "This operator at {place}: not shown ({reason}), {samples} departures observed",
    ("council_corridor_no_place", "ja"): (
        "この事業者の実績：路線軸を走る便が停まる停留所を時刻表から確かめられないため、示しません。"
    ),
    ("council_corridor_no_place", "en"): (
        "This operator's observed figures: not given, since its timetables confirm no place its trips along "
        "the corridor call at."
    ),
    ("council_corridor_others", "ja"): "ほかにこの路線軸を走る事業者：{names}",
    ("council_corridor_others", "en"): "Other operators running along it: {names}",
    ("council_corridor_others_none", "ja"): "ほかにこの路線軸を走る事業者：なし（読めた時刻表による）",
    ("council_corridor_others_none", "en"): "Other operators running along it: none (by the timetables read)",
    ("council_corridor_list_separator", "ja"): "、",
    ("council_corridor_list_separator", "en"): ", ",
    ("council_corridors_planned_note", "ja"): (
        "路線軸の便数は、隣り合う{k}か所以上の停留所に続けて停まる便を路線軸で一度だけ数えた時刻表の値で、"
        "事業者をまたいで合計できます。時刻表を読めない事業者は合計に含めず、0便とも数えません。"
    ),
    ("council_corridors_planned_note", "en"): (
        "Corridor trips count, once each, the timetabled trips calling at {k} or more of the corridor's "
        "neighbouring places in a row, and may be added across operators. An operator whose timetable cannot be "
        "read is left out of the total and never counted as zero trips."
    ),
    ("council_corridors_observed_note", "ja"): (
        "路線軸の実績は各停留所の画面と同じ値です。この事業者のその停留所でのすべての発車で、"
        "路線軸を走らない系統も含みます。路線軸を走る系統だけの値はありません。"
    ),
    ("council_corridors_observed_note", "en"): (
        "The corridors' observed figures are each place's own, the same as on the place's screen: every "
        "departure of this operator there, its routes that do not run along the corridor included. No figure "
        "is kept for the corridor's routes alone."
    ),
    ("council_corridors_not_pooled", "ja"): (
        "ほかの事業者の実績は示さず、順位も付けません。各値はその事業者のフィードが予測した遅延で、"
        "予測と実際の運行とのずれは事業者ごとに異なるためです。"
    ),
    ("council_corridors_not_pooled", "en"): (
        "Other operators' figures are not given and nothing is ranked: each figure is the delay that "
        "operator's feed predicted, and how far a feed's predictions differ from its buses' actual running "
        "differs by operator."
    ),
    ("council_corridors_definition", "ja"): (
        "路線軸の実績は、ここで選んだ定時の幅と系統・曜日・ダイヤ・時間帯の絞り込みによらず、"
        "期間のすべての発車を次の定義で読んでいます。{rule}"
    ),
    ("council_corridors_definition", "en"): (
        "The corridors' observed figures read every departure of the period, whatever on-time tolerance or "
        "route, day, service and time-band filter is chosen here, under this definition. {rule}"
    ),
    ("delay_certificate_day_marker", "ja"): "({offset:+d}日)",
    ("delay_certificate_day_marker", "en"): " ({offset:+d} day)",
    ("delay_certificate_empty", "ja"): "遅延{threshold}秒超の便はありませんでした。",
    ("delay_certificate_empty", "en"): "No trips exceeded the {threshold}s delay threshold.",
    ("delay_certificate_no_data", "ja"): "この期間・条件のリアルタイムデータはありません。",
    ("delay_certificate_no_data", "en"): "There is no live-feed data for this period and these conditions.",
    (
        "delay_certificate_unconfirmed",
        "ja",
    ): "遅延{threshold}秒超の便は見つかりませんでした。データの有無は確認できませんでした。",
    ("delay_certificate_unconfirmed", "en"): (
        "No trip over the {threshold}s delay threshold was found; "
        "whether the feed reported this period couldn't be checked."
    ),
    ("delay_certificate_summary", "ja"): "遅延{threshold}秒超の便: {count}件",
    ("delay_certificate_summary", "en"): "{count} trip(s) exceeded the {threshold}s delay threshold.",
    ("delay_certificate_summary_capped", "ja"): (
        "遅延{threshold}秒超の便: {count}件（日付順の先頭{shown}件を表示。残りは期間を絞って確認できます）"
    ),
    ("delay_certificate_summary_capped", "en"): (
        "{count} trip(s) exceeded the {threshold}s delay threshold; the earliest {shown} are listed. "
        "Narrow the date range to see the rest."
    ),
    ("delay_certificate_reference_footnote", "ja"): (
        "この一覧は、事業者が公開しているリアルタイムデータをもとに本サービスが作成した参考資料です。"
        "事業者が発行する遅延証明書ではありません。"
    ),
    ("delay_certificate_reference_footnote", "en"): (
        "This list is a reference document this service made from the real-time data the operator publishes. "
        "It is not a delay certificate issued by the operator."
    ),
    ("delay_certificate_threshold_footnote", "ja"): "遅延{threshold}秒超の便のみを掲載しています。",
    ("delay_certificate_threshold_footnote", "en"): "Only trips exceeding the {threshold}s delay threshold are listed.",
    ("delay_certificate_capped_footnote", "ja"): (
        "該当{count}件のうち、日付順の先頭{shown}件のみを掲載しています。残りは期間を絞って出力してください。"
    ),
    ("delay_certificate_capped_footnote", "en"): (
        "Only the earliest {shown} of {count} matching trips are listed. Narrow the date range to export the rest."
    ),
    ("csv_annotation_lead", "ja"): (
        "注釈{agency}：{from_date}〜{to_date}に重なる出来事{count}件（日付順）。"
        "数値はこれらの日を除いたり補正したりしていません。{scope}{filtered}"
    ),
    ("csv_annotation_lead", "en"): (
        "Annotations{agency} overlapping {from_date} to {to_date}: {count}, listed by date. "
        "The figures neither leave these days out nor adjust for them.{scope}{filtered}"
    ),
    ("csv_annotation_agency", "ja"): "（{agency}）",
    ("csv_annotation_agency", "en"): " for {agency}",
    ("csv_annotation_route", "ja"): "系統{route}のメモ・運行情報を含みます。",
    ("csv_annotation_route", "en"): " Route {route}'s notes and operator alerts are included.",
    ("csv_annotation_no_route", "ja"): "系統ごとのメモ・運行情報は、系統を1つ選んだときに載ります。",
    (
        "csv_annotation_no_route",
        "en",
    ): " A route's own notes and operator alerts are listed when one route is selected.",
    ("csv_annotation_agency_only", "ja"): "系統ごとのメモ・運行情報は含みません。",
    ("csv_annotation_agency_only", "en"): " Notes and operator alerts for single routes are not included.",
    ("csv_annotation_filtered", "ja"): "曜日・時間帯などの絞り込みにかかわらず、期間内の日付で選んでいます。",
    ("csv_annotation_filtered", "en"): (
        " They are chosen by date within the period, whatever the day-of-week, time or other filters."
    ),
    ("csv_annotation_days", "ja"): "{start}〜{end}",
    ("csv_annotation_days", "en"): "{start} to {end}",
    ("csv_annotation_overflow", "ja"): "ほか{count}件の注釈は載せていません（{kinds}）。期間を短くすると載ります。",
    (
        "csv_annotation_overflow",
        "en",
    ): "{count} more annotations are not listed ({kinds}). A shorter period lists them.",
    ("csv_annotation_rule", "ja"): "注釈の基準（{kind}）：{rule}",
    ("csv_annotation_rule", "en"): "Annotation rule ({kind}): {rule}",
    ("csv_annotation_failed", "ja"): "次の種類の注釈は読み込めず、載せていません：{kinds}",
    ("csv_annotation_failed", "en"): "These kinds of annotation could not be read and are not listed: {kinds}.",
}


def _t(template: str, locale: str, **vars: Any) -> str:
    """Resolve a localised template, JP fallback. See pipeline.query.tools._summary."""
    if locale not in ("ja", "en"):
        locale = "ja"
    tpl = _LOCALES.get((template, locale)) or _LOCALES.get((template, "ja"), template)
    try:
        return tpl.format(**vars) if vars else tpl
    except KeyError:
        return tpl


def _r(x) -> str:
    """Round a numeric DB value to 1 decimal place and return as a string.

    Delegates to ``pipeline.reports.rankings``'s ``_round1``, which matches
    Postgres's ``ROUND()`` (half away from zero) rather than plain Python
    ``round()`` (round-half-to-even). The row values rendered here (e.g.
    ``avg_min``) already arrive rounded to 2dp by that same convention;
    re-rounding them with a different rounding rule could land on a
    different digit than the value shown elsewhere (e.g. the Ask tab's raw
    table cell) for the exact same underlying number.

    Returns '—' for None/NULL values.
    """
    if x is None:
        return "—"
    return f"{_round1(x):.1f}"


def _service_prefix(intent: dict, locale: str) -> str:
    """Optional '{service}の' / '{service}: ' prefix when intent narrows by service."""
    service = intent.get("service")
    if not service:
        return ""
    return _t("service_suffix", locale, service=day_group_label(service, locale))


def _no_data(locale: str = "ja") -> str:
    """Default empty-result string for any FORMATTERS branch."""
    return _t("no_data", locale)


def _fmt_ranking(rows: list, intent: dict, locale: str) -> str:
    """Render a delay ranking into locale text, worst first, or best first
    when ``intent["sort_order"]`` is ``"asc"``.

    Row shape from ``compute_ranking`` is
    ``(route_code, service, avg_min, p50_min, p90_min, samples)``; ``service``
    names the active filter, the same on every row, so rows leave it out.
    """
    label = _service_prefix(intent, locale)
    lines = [
        _t(
            "ranking_row",
            locale,
            rank=i,
            route=r[0],
            avg=_r(r[2]),
            p50=_r(r[3]),
            p90=_r(r[4]),
            samples=r[5],
        )
        for i, r in enumerate(rows, 1)
    ]
    key = "ranking_header_best" if intent.get("sort_order") == "asc" else "ranking_header"
    return _t(key, locale, label=label, count=len(rows)) + "\n" + "\n".join(lines)


def _fmt_on_time(rows: list, intent: dict, locale: str) -> str:
    """Render the on-time-rate ranking. Row: ``(route, service, on_time_pct, avg_min, samples, ...)``."""
    label = _service_prefix(intent, locale)
    lines = [
        _t(
            "on_time_row",
            locale,
            rank=i,
            route=r[0],
            pct=_r(r[2]),
            avg=_r(r[3]),
            samples=r[4],
        )
        for i, r in enumerate(rows, 1)
    ]
    # Ascending puts the least punctual route at rank 1, which a plain
    # "ranking" header would read as the best.
    key = "on_time_header_worst" if intent.get("sort_order") == "asc" else "on_time_header"
    return _t(key, locale, label=label) + "\n" + "\n".join(lines)


def _fmt_worst_5min(rows: list, intent: dict, locale: str) -> str:
    """Render the >5min-delay-count ranking. Row: ``(route, service, late5_count, avg_min, samples)``."""
    label = _service_prefix(intent, locale)
    lines = [
        _t(
            "worst5_row",
            locale,
            rank=i,
            route=r[0],
            count=r[2],
            avg=_r(r[3]),
            samples=r[4],
        )
        for i, r in enumerate(rows, 1)
    ]
    return _t("worst5_header", locale, label=label) + "\n" + "\n".join(lines)


def _fmt_route_table(rows: list, intent: dict, locale: str) -> str:
    """Render the Routes table in its sorted order, the header naming the sort.

    Row: ``(route_code, avg_min, on_time_pct, late5_pct, late5_count, samples,
    early_pct, ...)``. ``intent`` carries ``sort`` (a ``ROUTE_TABLE_SORTS``
    key), ``order`` (``"worst"`` or ``"best"``) and ``early_departure_sec``,
    the threshold each row's early-departure rate counts past.
    """
    basis = _t(f"route_table_by_{intent['sort']}_{intent['order']}", locale)
    early_sec = duration_text(intent["early_departure_sec"], locale)
    lines = [
        _t(
            "route_table_row",
            locale,
            rank=i,
            route=r[0],
            avg=_r(r[1]),
            pct=_r(r[2]),
            early_sec=early_sec,
            early=_r(r[6]),
            share=_r(r[3]),
            count=r[4],
            samples=r[5],
        )
        for i, r in enumerate(rows, 1)
    ]
    header = _t("route_table_header", locale, label=_service_prefix(intent, locale), basis=basis)
    return header + "\n" + "\n".join(lines)


def _fmt_dow_ranking(rows: list, intent: dict, locale: str) -> str:
    """Render a day-type delay ranking.

    Each row is ``(route_code, service, dow, avg_min, samples)``. ``dow`` is
    the row's day-type label (平日 / 土日祝) or an ISODOW int (1..7);
    ``dow_label`` handles both shapes and honours the requested locale.
    ``intent["dow_group"]`` is ``"weekday"`` or ``"weekend"``, the two groups
    compute_dow_ranking takes.
    """
    header_key = "dow_header_weekend" if intent["dow_group"] == "weekend" else "dow_header_weekday"
    label = _service_prefix(intent, locale)
    lines = [
        _t(
            "dow_row",
            locale,
            rank=i,
            route=r[0],
            dow_label=dow_label(r[2], lang=locale),
            avg=_r(r[3]),
            samples=r[4],
        )
        for i, r in enumerate(rows, 1)
    ]
    return _t(header_key, locale, label=label) + "\n" + "\n".join(lines)


def _fmt_compare_ranking(rows: list, intent: dict, locale: str) -> str:
    """Render the 平日-vs-土日祝 delta ranking."""
    del intent  # no intent-derived flags today
    lines = []
    for i, r in enumerate(rows, 1):
        signed = float(r[4]) if len(r) >= 5 else (float(r[2] or 0) - float(r[1] or 0))
        if signed > 0:
            direction = _t("dir_weekend_gt", locale)
        elif signed < 0:
            direction = _t("dir_weekday_gt", locale)
        else:
            direction = _t("dir_equal", locale)
        lines.append(
            _t(
                "compare_row",
                locale,
                rank=i,
                route=r[0],
                weekday=_r(r[1]),
                weekend=_r(r[2]),
                delta=_r(r[3]),
                direction=direction,
            )
        )
    return _t("compare_header", locale) + "\n" + "\n".join(lines)


FORMATTERS = {
    "ranking": _fmt_ranking,
    "on_time": _fmt_on_time,
    "worst_5min": _fmt_worst_5min,
    "route_table": _fmt_route_table,
    "compare_ranking": _fmt_compare_ranking,
    "dow_ranking": _fmt_dow_ranking,
}


def format_result(query_type: str, rows, intent: dict, locale: str = "ja") -> str:
    """Public entry point: dispatch a result tuple list to its renderer.

    Unknown ``query_type`` and empty ``rows`` both fall back to :func:`_no_data`.
    ``locale`` ∈ {``"ja"``, ``"en"``} switches the rendered language; defaults
    to ``"ja"`` to preserve pre-i18n callers (tests, ad-hoc shells).
    """
    fmt = FORMATTERS.get(query_type)
    if not fmt:
        return _no_data(locale)
    if not rows:
        return _no_data(locale)
    return fmt(rows, intent, locale)


def format_trend_text(days: list, from_date, to_date, locale: str = "ja") -> str:
    """Locale-aware rendering for the Reports trend endpoint's text body.

    ``days`` entries can have ``avg_min=None, samples=0`` for a bucket with
    no observed data (nullable since migration 0028 — see
    ``pipeline.reports.rankings.compute_trend_series``). Those buckets are
    excluded from both the mean and the rendered "observed days" count via
    :func:`pipeline.reports.rankings._weighted_avg_min`'s own NULL-skipping,
    sample-weighted pooling — the same approach the Ask tab's ``time_series``
    tool uses on this same ``compute_trend_series`` output, so the two
    surfaces report the same headline number for identical underlying data.
    An empty ``days`` list hits the same ``avg is None`` branch below as an
    all-NULL one — ``_weighted_avg_min([])`` returns ``None`` too.
    """
    avg = _weighted_avg_min(days)
    if avg is None:
        return _t("trend_empty", locale)
    observed_days = sum(1 for d in days if d.get("avg_min") is not None)
    return _t("trend_header", locale, from_date=from_date, to_date=to_date, avg=avg, days=observed_days)


def format_dwell_run_text(payload: dict, locale: str = "ja") -> str:
    """Locale-aware text for the dwell/running-time decomposition report.

    ``payload`` is ``pipeline.reports.compute_dwell_run_decomposition``'s own
    dict shape -- ``available=False`` (worded by its ``unavailable_reason``,
    a ``pipeline.strategies.static_join.CoverageGapReason``) and
    ``time_band_supported=False`` (a time-band filter isn't servable for this
    decomposition yet) each get their own explicit copy, never a silently
    empty/zero table, and neither is the ``no_paired_samples`` reason an
    available payload can carry. An unavailable payload without a reason
    reads as never checked, the one cause that claims nothing about the
    feed.
    """
    if not payload.get("available"):
        reason = payload.get("unavailable_reason") or "never_probed"
        return _t(f"dwell_run_{reason}", locale, last_checked=payload.get("last_checked") or "")
    if not payload.get("time_band_supported", True):
        return _t("dwell_run_time_band_unsupported", locale)
    if payload.get("unavailable_reason") == "no_paired_samples":
        return _t("dwell_run_no_paired_samples", locale)
    routes = payload.get("routes") or []
    if not routes:
        return _no_data(locale)
    lines = [
        _t(
            "dwell_run_row",
            locale,
            rank=i,
            route=r["route_code"],
            dwell=_r(r["dwell_avg_sec"] / 60 if r.get("dwell_avg_sec") is not None else None),
            run=_r(r["run_avg_sec"] / 60 if r.get("run_avg_sec") is not None else None),
            dwell_samples=r.get("dwell_samples", 0),
            run_samples=r.get("run_samples", 0),
        )
        for i, r in enumerate(routes, 1)
    ]
    return _t("dwell_run_header", locale) + "\n" + "\n".join(lines)


def _tenth(value: float | None) -> str:
    """A share to a tenth as the agencies board prints it
    (:func:`pipeline.reports.comparability.tenth_as_printed`), or a dash."""
    return "—" if value is None else f"{tenth_as_printed(value):.1f}"


def _threshold(value: float) -> str:
    """A gate threshold as the board quotes it: 70, not 70.0."""
    return f"{value:g}"


def _comparison_reason(comparability: dict, locale: str) -> str:
    """The first check the gate fails, in the board's words, with the figure
    and the threshold it missed: the thresholds *comparability* carries, as a
    response or a snapshot of one states them, else the gate's own."""
    reason = comparability["reason"]
    thresholds = comparability.get("thresholds") or {}
    key = f"council_not_comparable_{reason}"
    if reason == "coverage_unknown":
        why = _t(f"council_coverage_unknown_{coverage_unknown_why(comparability)}", locale)
        return _t(key, locale, why=why)
    if reason == "coverage_low":
        return _t(
            key,
            locale,
            pct=_tenth(comparability["coverage_pct"]),
            min=_threshold(thresholds.get("min_coverage_pct", MIN_COVERAGE_PCT)),
        )
    if reason == "ci_wide":
        # Figures withheld by the gate keep their interval's width, not its bounds.
        width = comparability.get("ci_half_width")
        low, high = comparability["ci_low"], comparability["ci_high"]
        if width is None and low is not None and high is not None:
            width = ci_half_width_as_printed(low, high)
        half = "—" if width is None else f"{width:.1f}"
        return _t(key, locale, half=half, max=_threshold(thresholds.get("max_ci_half_width_pp", MAX_CI_HALF_WIDTH_PP)))
    if reason == "clamp_high":
        return _t(
            key,
            locale,
            pct=_tenth(comparability["clamp_pct"]),
            max=_threshold(thresholds.get("max_clamp_pct", MAX_CLAMP_PCT)),
        )
    return _t(key, locale)


def _comparison_lines(definition: DefinitionMeta, payload: dict, locale: str) -> list[str]:
    """Whether the agencies board would rank this agency, and, under a
    tolerance other than the board's, that the verdict still reads the
    board's definition, so its interval is not the headline figure's."""
    comparability = payload.get("comparability")
    if not comparability:
        return []
    if comparability["comparable"]:
        line = _t(
            "council_comparable",
            locale,
            coverage=_tenth(comparability["coverage_pct"]),
            low=_tenth(comparability["ci_low"]),
            high=_tenth(comparability["ci_high"]),
        )
    else:
        line = _t("council_not_comparable", locale, reason=_comparison_reason(comparability, locale))
    lines = [line]
    tolerance = (definition.early_tolerance_sec, definition.late_tolerance_sec)
    if tolerance != (BOARD_ON_TIME_DEFINITION.early_tolerance_sec, BOARD_ON_TIME_DEFINITION.late_tolerance_sec):
        lines.append(_t("council_comparison_definition", locale))
    return lines


def format_council_summary_footnotes(definition: DefinitionMeta, payload: dict, locale: str = "ja") -> list[str]:
    """Footnote lines for the monthly/annual council report template:
    the definition metadata
    (:func:`pipeline.reports.definition.format_definition_footnotes`) plus
    the scope, freshness and quality caveats a council audience needs before
    trusting the numbers next to them, and whether the agencies board would
    rank this agency against the others. Every line is derived from *definition*/*payload*'s
    own fields, never a fixed string, so a non-default tolerance/definition,
    a genuinely stale aggregate, or a low-quality feed each change the
    rendered footnotes to match -- the same guarantee
    ``format_definition_csv_line`` already gives the CSV export.
    """
    lines = list(format_definition_footnotes(definition, locale))
    if payload.get("filtered"):
        lines.append(_t("council_agency_wide_caveat", locale))
    if payload.get("is_stale"):
        lines.append(_t("council_stale_caveat", locale))
    # A stamp that states the period's clamp share has already footnoted it.
    clamp_pct = payload.get("clamp_pct")
    if definition.feed_quality is None:
        if clamp_pct is None:
            lines.append(_t("council_quality_unavailable", locale))
        elif clamp_pct > 0:
            lines.append(_t("council_quality_caveat", locale, clamp_pct=clamp_pct))
    missing = payload.get("delivered_missing")
    if payload.get("service_delivered_pct") is None and missing is not None:
        reason = _t(f"council_delivered_missing_{missing}", locale)
        lines.append(_t("council_delivered_missing", locale, reason=reason))
    # An agency with no plan at all already gets the no_plan reason above;
    # the coverage note is for a plan that covers only part of the period.
    covered, window = payload.get("covered_days"), payload.get("window_days")
    if payload.get("planned_trips") and covered is not None and window and covered < window:
        lines.append(_t("council_planned_coverage_caveat", locale, covered=covered, window=window))
    lines.extend(_comparison_lines(definition, payload, locale))
    return lines


def format_council_summary_text(
    payload: dict,
    definition: DefinitionMeta,
    agency_name: str,
    from_date: Any,
    to_date: Any,
    locale: str = "ja",
    corridors: dict | None = None,
) -> str:
    """Locale-aware prose body for the monthly/annual council report
    template: a headline (on-time rate, early-departure rate with the
    threshold it counts past, average delay, and the
    service-delivered rate where the feed measures it, labelled whole-agency
    when ``payload["filtered"]``) over
    ``[from_date, to_date]``, footnoted with the definition
    metadata and this agency's freshness/quality caveats
    (:func:`format_council_summary_footnotes`). ``payload`` is
    ``pipeline.reports.council.compute_council_summary``'s own dict shape.
    Given ``corridors``, the report's corridor section
    (:func:`format_council_corridors`) follows after one blank line, the only
    blank line in the text, so a reader showing that section its own way can
    cut it off there.
    """
    header = _t("council_header", locale, agency=agency_name, from_date=from_date, to_date=to_date)
    if not payload.get("samples"):
        body = _no_data(locale)
    else:
        early_pct = payload.get("early_departure_pct")
        early = ""
        if early_pct is not None and definition.early_departure_sec is not None:
            early_sec = duration_text(definition.early_departure_sec, locale)
            early = _t("council_headline_early", locale, early=_r(early_pct), early_sec=early_sec)
        body = _t(
            "council_headline",
            locale,
            on_time=_r(payload.get("on_time_pct")),
            early=early,
            avg=_r(payload.get("avg_delay_min")),
            samples=f"{payload['samples']:,}",
        )
        # A rate the feed cannot measure is left out of the headline; the
        # footnotes say why, which a bare "—%" would not.
        delivered = payload.get("service_delivered_pct")
        if delivered is not None:
            key = "council_headline_delivered_agency_wide" if payload.get("filtered") else "council_headline_delivered"
            body += _t(key, locale, delivered=_r(delivered))
    lines = [
        header,
        body,
        *(_footnote(f, locale) for f in format_council_summary_footnotes(definition, payload, locale)),
    ]
    text = "\n".join(lines)
    if corridors is None:
        return text
    section, notes = format_council_corridors(corridors, definition, payload, locale)
    return text + "\n\n" + "\n".join([*section, *(_footnote(f, locale) for f in notes)])


def _corridor_trips(n: int | None, locale: str) -> str:
    return _t("council_corridor_unknown", locale) if n is None else _t("council_corridor_trips", locale, n=f"{n:,}")


def _corridor_status(operator: dict, locale: str) -> str:
    reason = _t(f"council_corridor_status_{operator['status']}", locale)
    return _t("council_corridor_operator_status", locale, name=operator["agency_name"], reason=reason)


def _corridor_planned(day: dict, locale: str) -> str:
    share = day["own_share_pct"]
    line = _t(
        "council_corridor_planned",
        locale,
        day=_t(f"council_corridor_day_{day['day_type']}", locale),
        trips=_corridor_trips(day["trips"], locale),
        own=_corridor_trips(day["own_trips"], locale),
        share="" if share is None else _t("council_corridor_share", locale, pct=_r(share)),
    )
    if day["not_read"]:
        separator = _t("council_corridor_list_separator", locale)
        operators = separator.join(_corridor_status(o, locale) for o in day["not_read"])
        line += _t("council_corridor_not_read", locale, operators=operators)
    return line


def _corridor_observed(place: str, seen: dict, locale: str) -> str:
    samples = f"{seen['samples']:,}"
    if not seen["shown"]:
        reason = _comparison_reason(seen, locale)
        return _t("council_corridor_withheld", locale, place=place, reason=reason, samples=samples)
    return _t(
        "council_corridor_observed",
        locale,
        place=place,
        pct=_r(seen["on_time_pct"]),
        low=_tenth(seen["ci_low"]),
        high=_tenth(seen["ci_high"]),
        avg=_r(seen["avg_delay_min"]),
        samples=samples,
        coverage=_tenth(seen["coverage_pct"]),
    )


def _corridor_lines(corridor: dict, locale: str) -> list[str]:
    """One corridor: its places in order, its planned trips by day type, the
    operator's own figures at each place, and the other operators by name."""
    names = {p["position"]: p["name"] for p in corridor["points"]}

    def place(position: int) -> str:
        return names.get(position) or _t("council_corridor_unresolved", locale)

    arrow = _t("council_corridor_arrow", locale)
    places = arrow.join(place(p["position"]) for p in corridor["points"])
    lines = [_t("council_corridor_title", locale, name=corridor["name"], places=places)]
    if corridor["broken"]:
        lines.append(_t("council_corridor_broken", locale))
    lines.extend(_corridor_planned(day, locale) for day in corridor["planned"])
    if not corridor["observed"]:
        lines.append(_t("council_corridor_no_place", locale))
    lines.extend(_corridor_observed(place(row["position"]), row["observed"], locale) for row in corridor["observed"])
    others = [o["agency_name"] for o in corridor["others"]]
    if others:
        lines.append(
            _t("council_corridor_others", locale, names=_t("council_corridor_list_separator", locale).join(others))
        )
    else:
        lines.append(_t("council_corridor_others_none", locale))
    return lines


def format_council_corridors(
    section: dict, definition: DefinitionMeta, payload: dict, locale: str = "ja"
) -> tuple[list[str], list[str]]:
    """The council report's corridor section
    (:func:`pipeline.reports.corridors.council_corridors` with its date and
    stamp) as ``(lines, footnotes)``: each corridor in the order given, which
    is by name. A section that could not be read says so, never that no
    corridor is run along; one with no corridor says so in one line."""
    lines = [_t("council_corridors_header", locale, date=section["date"])]
    corridors = section["corridors"]
    k = section["min_consecutive_places"]
    if corridors is None:
        return [*lines, _t("council_corridors_unavailable", locale)], []
    if not corridors:
        return [*lines, _t("council_corridors_none", locale, k=k)], []
    for corridor in corridors:
        lines.extend(_corridor_lines(corridor, locale))
    notes = [
        _t("council_corridors_planned_note", locale, k=k),
        _t("council_corridors_observed_note", locale),
        _t("council_corridors_not_pooled", locale),
    ]
    own: DefinitionMeta | None = section.get("definition")
    if own is not None:
        window = (own.early_tolerance_sec, own.late_tolerance_sec)
        if payload.get("filtered") or window != (definition.early_tolerance_sec, definition.late_tolerance_sec):
            rule = format_definition_footnotes(own, locale)[0]
            notes.append(_t("council_corridors_definition", locale, rule=rule))
    return lines, notes


_CORRIDOR_PLANNED_COLUMNS = {
    "ja": [
        "路線軸",
        "停留所の並び",
        "途切れ",
        "曜日区分",
        "全事業者の計画便数",
        "この事業者の計画便数",
        "この事業者の割合(%)",
        "時刻表を読めない事業者",
        "ほかに走る事業者",
    ],
    "en": [
        "Corridor",
        "Places in order",
        "Broken",
        "Day type",
        "Planned trips, all operators",
        "Planned trips, this operator",
        "This operator's share (%)",
        "Operators whose timetable was not read",
        "Other operators running along it",
    ],
}
_CORRIDOR_OBSERVED_COLUMNS = {
    "ja": [
        "路線軸",
        "停留所",
        "観測した発車",
        "定時率(%)",
        "定時率95%区間下限(%)",
        "定時率95%区間上限(%)",
        "平均遅延(分)",
        "観測カバー率(%)",
        "表示しない理由",
    ],
    "en": [
        "Corridor",
        "Place",
        "Departures observed",
        "On time (%)",
        "On time 95% interval low (%)",
        "On time 95% interval high (%)",
        "Mean delay (min)",
        "Coverage (%)",
        "Why not shown",
    ],
}
_YES_NO = {"ja": ("はい", "いいえ"), "en": ("yes", "no")}

# Column positions in the rows of council_corridor_tables, by the column lists
# above, for an export that picks some of them.
CORRIDOR_PLANNED_TRIPS = 4
CORRIDOR_PLANNED_OWN_TRIPS = 5
CORRIDOR_OBSERVED_NAME = 0
CORRIDOR_OBSERVED_PLACE = 1
CORRIDOR_OBSERVED_DEPARTURES = 2
CORRIDOR_OBSERVED_ON_TIME = 3
CORRIDOR_OBSERVED_AVG_DELAY = 6
CORRIDOR_OBSERVED_COVERAGE = 7


def council_comparison_reason(comparability: dict, locale: str = "ja") -> str:
    """Why the comparability gate withholds *comparability*'s figures, in the
    board's words with the figure and the threshold it missed: the reason
    the council report's text and its exports both state."""
    return _comparison_reason(comparability, "en" if locale == "en" else "ja")


def council_comparison_lines(definition: DefinitionMeta, comparability: dict | None, locale: str = "ja") -> list[str]:
    """The council report's verdict lines (whether the agencies board would
    rank the agency, and under another tolerance that the verdict reads the
    board's), unmarked, as its footnotes state them."""
    return _comparison_lines(definition, {"comparability": comparability}, "en" if locale == "en" else "ja")


def council_corridor_tables(section: dict, locale: str = "ja") -> tuple[list[list[Any]], list[list[Any]]] | None:
    """The corridor section's two tables, each its column header then its
    rows: the planned trips per corridor and day type, and the operator's own
    figures per corridor and place. A figure that is unknown, or that the
    gate withholds, is None, for each export to write its own way. None when
    the section has no table: its corridors could not be read, or it has
    none."""
    locale = "en" if locale == "en" else "ja"
    corridors = section["corridors"]
    if not corridors:
        return None
    separator = _t("council_corridor_list_separator", locale)
    yes, no = _YES_NO[locale]
    # The thresholds the section was judged by, frozen with it in a snapshot.
    thresholds = {"thresholds": section["comparability"]} if section.get("comparability") else {}
    planned: list[list[Any]] = [_CORRIDOR_PLANNED_COLUMNS[locale]]
    observed: list[list[Any]] = [_CORRIDOR_OBSERVED_COLUMNS[locale]]
    for corridor in corridors:
        names = {p["position"]: p["name"] or _t("council_corridor_unresolved", locale) for p in corridor["points"]}
        places = _t("council_corridor_arrow", locale).join(names[p["position"]] for p in corridor["points"])
        others = separator.join(o["agency_name"] for o in corridor["others"])
        for day in corridor["planned"]:
            planned.append(
                [
                    corridor["name"],
                    places,
                    yes if corridor["broken"] else no,
                    _t(f"council_corridor_day_{day['day_type']}", locale),
                    day["trips"],
                    day["own_trips"],
                    day["own_share_pct"],
                    separator.join(_corridor_status(o, locale) for o in day["not_read"]),
                    others,
                ]
            )
        for row in corridor["observed"]:
            seen = row["observed"]
            shown = seen["shown"]
            observed.append(
                [
                    corridor["name"],
                    names[row["position"]],
                    seen["samples"],
                    seen["on_time_pct"] if shown else None,
                    seen["ci_low"] if shown else None,
                    seen["ci_high"] if shown else None,
                    seen["avg_delay_min"] if shown else None,
                    seen["coverage_pct"],
                    None if shown else _comparison_reason({**seen, **thresholds}, locale),
                ]
            )
    return planned, observed


# The planned table's trip counts, which the CSV writes as "unknown" rather
# than a blank a spreadsheet would sum as zero.
_CORRIDOR_PLANNED_TRIP_COLUMNS = (CORRIDOR_PLANNED_TRIPS, CORRIDOR_PLANNED_OWN_TRIPS)


def format_council_corridors_csv(section: dict, locale: str = "ja") -> list[list[Any]]:
    """The corridor section as CSV rows: its heading, then either one line
    saying it could not be read or that no corridor is run along, or the two
    tables of :func:`council_corridor_tables`. An unknown count reads
    "unknown", never a blank a spreadsheet would sum as zero; any other
    figure it lacks is blank."""
    locale = "en" if locale == "en" else "ja"
    rows: list[list[Any]] = [[_t("council_corridors_header", locale, date=section["date"])]]
    tables = council_corridor_tables(section, locale)
    if tables is None:
        if section["corridors"] is None:
            return [*rows, [_t("council_corridors_unavailable", locale)]]
        return [*rows, [_t("council_corridors_none", locale, k=section["min_consecutive_places"])]]
    planned, observed = tables
    unknown = _t("council_corridor_unknown", locale)
    rows.append(planned[0])
    for row in planned[1:]:
        rows.append(
            [
                (unknown if i in _CORRIDOR_PLANNED_TRIP_COLUMNS else "") if cell is None else cell
                for i, cell in enumerate(row)
            ]
        )
    return [*rows, [], observed[0], *[["" if cell is None else cell for cell in row] for row in observed[1:]]]


def _footnote(line: str, locale: str) -> str:
    """*line* as a text body's footnote, under the mark the screens split on."""
    return f"{'* ' if locale == 'en' else '※'}{line}"


def format_delay_certificate_footnotes(threshold_sec: int, shown: int, total: int, locale: str = "ja") -> list[str]:
    """The CSV export's caveats, mirroring :func:`format_council_summary_footnotes`'s
    pattern: that the list is the service's reference document and not the
    operator's delay certificate, the exceeds-threshold used, and, when the
    row cap cut the list (*shown* of *total* qualifying trips), that the file
    is not the whole set.
    """
    lines = [
        _t("delay_certificate_reference_footnote", locale),
        _t("delay_certificate_threshold_footnote", locale, threshold=threshold_sec),
    ]
    if total > shown:
        lines.append(_t("delay_certificate_capped_footnote", locale, count=total, shown=shown))
    return lines


#: How many annotations a CSV preamble lists before it names the rest only by
#: count: past this, the preamble outgrows the table it introduces.
ANNOTATION_ROWS_MAX = 50

_LIST_SEPARATOR: dict[str, str] = {lang: common["list_separator"] for lang, common in locale_block("common").items()}


def _with_runs_merged(annotations: Sequence[Annotation]) -> list[Annotation]:
    """*annotations* with each run of consecutive live-sampled days as one
    span: such a day carries no figure of its own, and an agency collected
    live is live-sampled day after day."""
    others = [a for a in annotations if a.kind != "live_sampled_day"]
    runs: list[Annotation] = []
    for a in sorted((a for a in annotations if a.kind == "live_sampled_day"), key=lambda a: a.start_date):
        if runs and runs[-1].end_date + timedelta(days=1) >= a.start_date:
            runs[-1] = runs[-1]._replace(end_date=max(runs[-1].end_date, a.end_date))
        else:
            runs.append(a)
    # Stable, so the read's order (pipeline.reports.annotations.order_key) holds within a day and kind.
    return sorted([*others, *runs], key=lambda a: (a.start_date, KIND_ORDER.index(a.kind)))


def _kinds_text(kinds: Sequence[AnnotationKind], locale: str) -> str:
    sep = _LIST_SEPARATOR.get(locale, _LIST_SEPARATOR["ja"])
    return sep.join(kind_label(k, locale) for k in KIND_ORDER if k in kinds)


def format_annotation_footnotes(
    annotations: Sequence[Annotation],
    failed: Sequence[AnnotationKind],
    *,
    from_date: date,
    to_date: date,
    route: str | None,
    filtered: bool,
    route_choice: bool = True,
    agency: str | None = None,
    locale: str = "ja",
    limit: int = ANNOTATION_ROWS_MAX,
) -> list[str]:
    """A CSV preamble's annotation rows (pipeline.reports.annotations): what
    happened on the period's days that may explain its figures, so a reader
    citing the file sees the same holidays, heavy rain, timetable changes,
    notes and operator alerts the chart marks. No rows when there is nothing
    to say.

    A lead row states the count and that the figures are not adjusted for
    these days; then one row per annotation in date order, the chart's hover
    sentence with ISO dates. Past *limit*, the typed kinds (notes, alerts) are
    kept before the automatic ones and the rest are named by count and kind.
    Then the rule behind each kind listed, the weather source when heavy rain
    is listed, and the kinds whose read failed. Rows that read the same are
    written once: annotations read for two routes both carry the agency's own.

    *route* names the routes whose own notes and alerts *annotations*
    includes. With none, the lead says how to include them when the export
    lets its reader select one route (*route_choice*), and that they are left
    out when it does not. *filtered* says the request narrows the days or
    hours some other way, which the annotations, chosen by date, do not
    follow. *agency* names the operator in the lead, for a file whose figures
    span more than one.
    """
    if not annotations and not failed:
        return []

    def dates(a: Annotation) -> str:
        start, end = a.start_date.isoformat(), a.end_date.isoformat()
        return start if start == end else _t("csv_annotation_days", locale, start=start, end=end)

    distinct: dict[str, Annotation] = {}
    for a in _with_runs_merged(annotations):
        distinct.setdefault(annotation_line(a, dates(a), locale), a)
    items = list(distinct.values())
    kept = sorted(sorted(range(len(items)), key=lambda i: KIND_ORDER.index(items[i].kind))[:limit])
    shown = [items[i] for i in kept]
    left_out = [items[i] for i in sorted(set(range(len(items))) - set(kept))]
    if route is not None:
        scope = _t("csv_annotation_route", locale, route=route)
    else:
        scope = _t("csv_annotation_no_route" if route_choice else "csv_annotation_agency_only", locale)
    lines = [
        _t(
            "csv_annotation_lead",
            locale,
            agency=_t("csv_annotation_agency", locale, agency=agency) if agency is not None else "",
            count=len(items),
            from_date=from_date.isoformat(),
            to_date=to_date.isoformat(),
            scope=scope,
            filtered=_t("csv_annotation_filtered", locale) if filtered else "",
        ),
        *(annotation_line(a, dates(a), locale) for a in shown),
    ]
    if left_out:
        lines.append(
            _t(
                "csv_annotation_overflow",
                locale,
                count=len(left_out),
                kinds=_kinds_text([a.kind for a in left_out], locale),
            )
        )
    listed = {a.kind for a in shown}
    lines += [
        _t("csv_annotation_rule", locale, kind=kind_label(k, locale), rule=rule_text(k, locale))
        for k in KIND_ORDER
        if k in listed
    ]
    if "weather_extreme" in listed:
        lines.append(weather_attribution(locale))
    if failed:
        lines.append(_t("csv_annotation_failed", locale, kinds=_kinds_text(failed, locale)))
    return lines


def format_day_marker(offset: int, locale: str = "ja") -> str:
    """The marker a delay certificate's actual time carries when it lands *offset* days off its scheduled one."""
    return _t("delay_certificate_day_marker", locale, offset=offset)


def format_delay_certificate_text(
    rows: list,
    threshold_sec: int,
    total: int,
    locale: str = "ja",
    observed: bool | None = True,
    *,
    definition: DefinitionMeta,
) -> str:
    """Locale-aware summary line for the delay-certificate export -- a short
    count + threshold statement, not a per-row transcript (this export can
    run to hundreds of rows; the full detail belongs in the CSV/JSON rows,
    not this text body). The count is *total*, every qualifying trip, which
    the row cap can leave larger than ``len(rows)``. An empty list says "no
    trip exceeded" only when the feed reported the scope (``observed`` True);
    otherwise it says there is no data, or that which one couldn't be checked.
    It is footnoted with the definition's stamp, as the council report is.
    """
    summary = _delay_certificate_summary(rows, threshold_sec, total, locale, observed)
    return "\n".join([summary, *(_footnote(line, locale) for line in format_stamp_lines(definition, locale))])


def _delay_certificate_summary(rows: list, threshold_sec: int, total: int, locale: str, observed: bool | None) -> str:
    if not rows:
        if observed is False:
            return _t("delay_certificate_no_data", locale)
        if observed is None:
            return _t("delay_certificate_unconfirmed", locale, threshold=threshold_sec)
        return _t("delay_certificate_empty", locale, threshold=threshold_sec)
    if total > len(rows):
        return _t("delay_certificate_summary_capped", locale, count=total, shown=len(rows), threshold=threshold_sec)
    return _t("delay_certificate_summary", locale, count=total, threshold=threshold_sec)
