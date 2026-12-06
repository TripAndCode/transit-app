"""Render DigestData to calm Markdown, in ja or en. Pure — no DB, no I/O.

Strings live in _DIGEST_LOCALES with the same (key, lang) shape and JP-fallback
as pipeline/query/tools.py, kept local to the digest package. Calm framing: a
plain headline, bounded movers, quiet pipeline-health footer — no alarm wording.
"""

from typing import Any

from pipeline.agg_registry import METHOD_VERSION
from pipeline.digest.models import DigestData
from pipeline.reports.definition import VALUE_BASIS, value_basis_text

_DIGEST_LOCALES: dict[tuple[str, str], str] = {
    ("title", "ja"): "日次ダイジェスト {day}",
    ("title", "en"): "Daily digest {day}",
    ("network", "ja"): "ネットワーク平均遅延: {avg}分（観測 {n:,} 件）",
    ("network", "en"): "Network avg delay: {avg} min ({n:,} observations)",
    ("network_no_data", "ja"): "対象日のデータがありません。",
    ("network_no_data", "en"): "No data for this day.",
    ("agency_headline", "ja"): "平均 {avg}分（観測 {n:,} 件）、基準比 {delta:+.1f}分（基準のある系統の観測 {bn:,} 件）",
    ("agency_headline", "en"): (
        "Avg {avg} min ({n:,} observations), vs baseline {delta:+.1f} min ({bn:,} observations on routes with a "
        "baseline)"
    ),
    ("agency_headline_no_base", "ja"): "平均 {avg}分（観測 {n:,} 件）",
    ("agency_headline_no_base", "en"): "Avg {avg} min ({n:,} observations)",
    ("agency_no_data", "ja"): "{day} のデータなし",
    ("agency_no_data", "en"): "No data for {day}",
    ("mover", "ja"): "- {route}: {avg}分（基準比 {dev:+.1f}分、観測 {n:,} 件）{conf}",
    ("mover", "en"): "- {route}: {avg} min (vs baseline {dev:+.1f} min, {n:,} observations){conf}",
    ("movers_none", "ja"): "- 悪化した系統なし",
    ("movers_none", "en"): "- No worsening routes",
    (
        "section_provisional",
        "ja",
    ): "※この事業者の数値はリアルタイム取得のみに基づく暫定値です。アーカイブでの確定前です。",
    ("section_provisional", "en"): (
        "* This agency's figures rest on real-time polls alone and are provisional until the archive confirms them."
    ),
    ("section_stale", "ja"): "※この事業者の集計はこの日の取り込みに追いついていません。数値は確定前です。",
    (
        "section_stale",
        "en",
    ): "* This agency's aggregates have not caught up with the day's data; the figures are not final.",
    ("low_conf", "ja"): " ※観測数が少ない",
    ("low_conf", "en"): " (few observations)",
    ("feed_health", "ja"): "{name} フィード健全性: {clamp}/{raw} 件が異常値",
    ("feed_health", "en"): "{name} feed health: {clamp}/{raw} readings clamped",
    ("stale", "ja"): "鮮度警告: 集計が遅延している事業者 {names}",
    ("stale", "en"): "Freshness: aggregates lagging for {names}",
    ("fresh", "ja"): "鮮度: 全事業者最新",
    ("fresh", "en"): "Freshness: all agencies current",
    ("stale_unknown", "ja"): "鮮度: 確認できませんでした",
    ("stale_unknown", "en"): "Freshness: could not be checked",
    ("basis_period", "ja"): "対象日: {day}（日本時間の運行日）",
    ("basis_period", "en"): "Day: {day} (service day, Japan time)",
    ("basis_delay", "ja"): "遅延: 停留所イベントごとの出発遅延の平均。{value_basis}",
    ("basis_delay", "en"): "Delay: mean departure delay per stop event, {value_basis}",
    ("basis_baseline", "ja"): "基準: 系統ごとの、蓄積した全期間の平均遅延",
    ("basis_baseline", "en"): "Baseline: each route's mean delay over all the history held",
    ("basis_method", "ja"): "算出方法: {method}",
    ("basis_method", "en"): "Method version: {method}",
}


def _t(key: str, lang: str, **vars: Any) -> str:
    if lang not in ("ja", "en"):
        lang = "ja"
    tpl = _DIGEST_LOCALES.get((key, lang)) or _DIGEST_LOCALES.get((key, "ja"), key)
    try:
        return tpl.format(**vars) if vars else tpl
    except (KeyError, IndexError):
        return tpl


def render_digest(data: DigestData, locale: str = "ja") -> str:
    day = data.target_day.isoformat()
    lines = ["## " + _t("title", locale, day=day), ""]

    # Always emit a network summary line: the avg when we have one, else the
    # no-data line. Per-agency sections still render below either way.
    if data.network_avg_delay_min is not None:
        lines.append(_t("network", locale, avg=data.network_avg_delay_min, n=data.network_samples))
    else:
        lines.append(_t("network_no_data", locale))

    if not data.sections:
        return "\n".join([*lines, "", "---", *_basis(day, locale)])

    for s in data.sections:
        lines += ["", "### " + s.agency_name]
        if not s.has_data:
            lines.append(_t("agency_no_data", locale, day=day))
            continue
        if s.source in ("live", "unknown"):
            lines.append(_t("section_provisional", locale))
        if s.is_stale:
            lines.append(_t("section_stale", locale))
        if s.delta_min is not None:
            lines.append(
                _t(
                    "agency_headline",
                    locale,
                    avg=s.avg_delay_min,
                    delta=s.delta_min,
                    n=s.samples,
                    bn=s.baseline_samples,
                )
            )
        else:
            lines.append(_t("agency_headline_no_base", locale, avg=s.avg_delay_min, n=s.samples))
        if s.movers:
            for m in s.movers:
                conf = _t("low_conf", locale) if m.low_confidence else ""
                lines.append(
                    _t(
                        "mover",
                        locale,
                        route=m.route_code,
                        avg=m.avg_delay_min,
                        dev=m.deviation_min,
                        n=m.samples,
                        conf=conf,
                    )
                )
        else:
            lines.append(_t("movers_none", locale))

    lines += ["", "---"]
    for s in data.sections:
        # Skip the feed-health line for an agency with no readings (avoid "0/0").
        if s.raw_samples == 0:
            continue
        lines.append(_t("feed_health", locale, name=s.agency_name, clamp=s.clamp_count, raw=s.raw_samples))
    # staleness_known=False means the ClickHouse probe backing every
    # section's is_stale failed (see build_digest) — every section's
    # is_stale is False in that case too (probe never ran), which is
    # indistinguishable from "probe ran, found nothing stale" unless this
    # flag is checked first. Falling through to "fresh" here would render an
    # affirmative "all agencies current" claim at exactly the moment
    # freshness is actually unknown — worse than saying nothing, since this
    # rendered Markdown is the digest's only output surface.
    if not data.staleness_known:
        lines.append(_t("stale_unknown", locale))
    else:
        stale = [s.agency_name for s in data.sections if s.is_stale]
        lines.append(_t("stale", locale, names=", ".join(stale)) if stale else _t("fresh", locale))
    lines += _basis(day, locale)
    return "\n".join(lines)


def digest_subject(data: DigestData, locale: str = "ja") -> str:
    return _t("title", locale, day=data.target_day.isoformat())


def _basis(day: str, locale: str) -> list[str]:
    """What every figure above is: its day, its definition and the method
    version it was computed with."""
    lang = "en" if locale == "en" else "ja"
    return [
        _t("basis_period", lang, day=day),
        _t("basis_delay", lang, value_basis=value_basis_text(VALUE_BASIS, lang)),
        _t("basis_baseline", lang),
        _t("basis_method", lang, method=METHOD_VERSION),
    ]
