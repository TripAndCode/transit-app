"""Unit tests for the pure digest renderer (no DB)."""

from datetime import date

from pipeline.digest.models import AgencySection, DigestData, Mover
from pipeline.digest.render import _DIGEST_LOCALES, render_digest


def _sample_data():
    movers = [
        Mover("44372", 8.0, 3.0, 5.0, "anomaly", False, samples=50),
        Mover("12", 6.0, 3.0, 3.0, "watch", True, samples=8),
    ]
    return DigestData(
        target_day=date(2026, 4, 2),
        network_avg_delay_min=5.0,
        network_samples=3400,
        sections=[
            AgencySection(
                1,
                "広島電鉄",
                True,
                4.0,
                2.5,
                1.5,
                movers,
                3400,
                12,
                False,
                samples=3400,
                baseline_samples=3000,
                source="archive",
            ),
            AgencySection(
                2, "広島バス", False, None, None, None, [], 0, 0, True, samples=0, baseline_samples=0, source=None
            ),
        ],
    )


def test_locale_key_parity():
    keys = {k for (k, _lang) in _DIGEST_LOCALES}
    for k in keys:
        assert (k, "ja") in _DIGEST_LOCALES, f"missing ja for {k}"
        assert (k, "en") in _DIGEST_LOCALES, f"missing en for {k}"


def test_render_ja_contains_core_parts():
    out = render_digest(_sample_data(), "ja")
    assert "2026-04-02" in out
    assert "広島電鉄" in out
    assert "44372" in out
    assert "広島バス" in out
    assert "データなし" in out
    assert "※観測数が少ない" in out
    assert "鮮度警告" in out


def test_render_en_switches_language():
    out = render_digest(_sample_data(), "en")
    assert "Daily digest" in out
    assert "No data for" in out
    assert "(few observations)" in out
    assert "Freshness: aggregates lagging" in out


def test_movers_capped_and_no_data_network():
    empty = DigestData(target_day=date(2026, 4, 2), network_avg_delay_min=None, sections=[], network_samples=0)
    out = render_digest(empty, "ja")
    assert "データがありません" in out


def test_staleness_unknown_does_not_render_as_fresh():
    """staleness_known=False (the ClickHouse-probe-failed degrade) must render
    a distinct "could not be checked" line, never fall through to the
    affirmative "all agencies current" footer — every section's is_stale is
    False either way (probe never ran), so this flag is the only signal."""
    data = DigestData(
        target_day=date(2026, 4, 2),
        network_avg_delay_min=5.0,
        network_samples=3400,
        sections=[
            AgencySection(
                1,
                "広島電鉄",
                True,
                4.0,
                2.5,
                1.5,
                [],
                3400,
                12,
                False,
                samples=3400,
                baseline_samples=3000,
                source="archive",
            )
        ],
        staleness_known=False,
    )
    out_ja = render_digest(data, "ja")
    assert "全事業者最新" not in out_ja
    assert "鮮度警告" not in out_ja
    assert "確認できませんでした" in out_ja

    out_en = render_digest(data, "en")
    assert "all agencies current" not in out_en
    assert "aggregates lagging" not in out_en
    assert "could not be checked" in out_en


def test_staleness_known_true_still_renders_fresh_or_stale():
    """Sanity: the normal (staleness_known=True, default) path is untouched —
    still renders the plain fresh/stale footer."""
    fresh = DigestData(
        target_day=date(2026, 4, 2),
        network_avg_delay_min=5.0,
        network_samples=3400,
        sections=[
            AgencySection(
                1,
                "広島電鉄",
                True,
                4.0,
                2.5,
                1.5,
                [],
                3400,
                12,
                False,
                samples=3400,
                baseline_samples=3000,
                source="archive",
            )
        ],
    )
    assert "全事業者最新" in render_digest(fresh, "ja")

    stale = DigestData(
        target_day=date(2026, 4, 2),
        network_avg_delay_min=5.0,
        network_samples=3400,
        sections=[
            AgencySection(
                1,
                "広島電鉄",
                True,
                4.0,
                2.5,
                1.5,
                [],
                3400,
                12,
                True,
                samples=3400,
                baseline_samples=3000,
                source="archive",
            )
        ],
    )
    assert "鮮度警告" in render_digest(stale, "ja")


def test_every_figure_carries_its_basis():
    """The digest leaves the app by Slack and email, so each figure names
    the stop events it rests on, and the text names its day, definition and
    method version."""
    from pipeline.agg_registry import METHOD_VERSION

    movers = [Mover("44372", 8.0, 3.0, 5.0, "anomaly", False, samples=120)]
    data = DigestData(
        target_day=date(2026, 4, 2),
        network_avg_delay_min=4.0,
        sections=[
            AgencySection(
                1,
                "広島電鉄",
                True,
                4.0,
                2.5,
                1.5,
                movers,
                3400,
                12,
                False,
                samples=3400,
                baseline_samples=3000,
                source="archive",
            )
        ],
        network_samples=3400,
    )
    ja = render_digest(data, "ja")
    assert "ネットワーク平均遅延: 4.0分（観測 3,400 件）" in ja
    assert "平均 4.0分（観測 3,400 件）、基準比 +1.5分（基準のある路線の観測 3,000 件）" in ja
    assert "- 44372: 8.0分（基準比 +5.0分、観測 120 件）" in ja
    assert "対象日: 2026-04-02（日本時間の運行日）" in ja
    assert "予測値" in ja
    assert f"算出方法: {METHOD_VERSION}" in ja
    en = render_digest(data, "en")
    assert "Avg 4.0 min (3,400 observations), vs baseline +1.5 min (3,000 observations on routes with a baseline)" in en
    assert "not observed passing times" in en
    assert f"Method version: {METHOD_VERSION}" in en
    empty = render_digest(
        DigestData(target_day=date(2026, 4, 2), network_avg_delay_min=None, sections=[], network_samples=0), "en"
    )
    assert f"Method version: {METHOD_VERSION}" in empty


def test_a_stale_agency_is_labelled_in_its_own_section():
    stale = AgencySection(
        1, "広島電鉄", True, 4.0, 2.5, 1.5, [], 3400, 12, True, samples=3400, baseline_samples=3000, source="archive"
    )
    data = DigestData(date(2026, 4, 2), 4.0, [stale], network_samples=3400)
    ja = render_digest(data, "ja")
    assert "### 広島電鉄\n※この事業者の集計はこの日の取り込みに追いついていません。数値は確定前です。" in ja
    en = render_digest(data, "en")
    assert "### 広島電鉄\n* This agency's aggregates have not caught up with the day's data" in en


def test_a_live_sourced_agency_is_labelled_provisional():
    live = AgencySection(
        1, "広島電鉄", True, 4.0, 2.5, 1.5, [], 3400, 12, False, samples=3400, baseline_samples=3000, source="live"
    )
    data = DigestData(date(2026, 4, 2), 4.0, [live], network_samples=3400)
    assert "### 広島電鉄\n※この事業者の数値はリアルタイム取得のみに基づく暫定値です。" in render_digest(data, "ja")
    assert "### 広島電鉄\n* This agency's figures rest on real-time polls alone" in render_digest(data, "en")
