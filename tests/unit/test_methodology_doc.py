"""The methodology documents stay in step with the method they describe.

Each document's changelog is generated from ``METHOD_VERSIONS``
(``scripts/render_method_changelog.py``), so a new method version fails here
until both documents carry it. The two languages keep the same sections, and
the links every export and the app footer print lead to them. The
comparability thresholds they state are the gate's own.
"""

import re
from pathlib import Path
from typing import get_args

import pytest

from pipeline import feed_quality, feed_quality_grade, poll_outages
from pipeline.agg_registry import METHOD_VERSION, METHOD_VERSIONS, MethodVersion
from pipeline.reports import comparability
from pipeline.reports.definition import METHODOLOGY_URLS
from pipeline.strategies import static_join
from scripts import render_method_changelog as changelog

ROOT = Path(__file__).resolve().parents[2]
REPO_BLOB = "https://github.com/TripAndCode/transit-app/blob/main/"


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_each_document_carries_the_changelog_method_versions_makes(locale):
    path = changelog.DOCS[locale]
    block = changelog.section(path.read_text(encoding="utf-8"))
    assert block == changelog.render(locale), (
        f"{path.relative_to(ROOT)}'s method changelog is not what METHOD_VERSIONS makes: run `{changelog.COMMAND}`"
    )


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_the_changelog_names_the_current_method_first(locale):
    rows = [line for line in changelog.render(locale).splitlines() if line.startswith("| `")]
    assert [row.split("`")[1] for row in rows] == [entry.version for entry in reversed(METHOD_VERSIONS)]
    assert f"`{METHOD_VERSION}`" in changelog.render(locale).split("\n|", 1)[0]


def test_a_new_method_version_leaves_the_documents_stale():
    later = (*METHOD_VERSIONS, MethodVersion("2099.1.0", {"agg_route_daily": 99, "agg_stop_routes": None}))
    block = changelog.render("en", later)
    assert block != changelog.render("en")
    assert "| `2099.1.0` | `agg_route_daily` " in block
    assert "`agg_stop_routes` " in block and " → retired" in block


def test_rewriting_replaces_only_the_block():
    text = f"# Title\n\nbefore\n\n{changelog.START}\nold\n{changelog.END}\n\nafter\n"
    assert changelog.rewritten(text, "ja") == f"# Title\n\nbefore\n\n{changelog.render('ja')}\n\nafter\n"
    with pytest.raises(ValueError):
        changelog.rewritten("# no block\n", "ja")


def _headings(path: Path) -> list[str]:
    return [line.split(" ", 1)[0] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("#")]


def test_both_languages_have_the_same_outline():
    assert _headings(changelog.DOCS["ja"]) == _headings(changelog.DOCS["en"]), (
        "docs/methodology.md and docs/methodology.en.md must keep the same sections in the same order"
    )


def test_the_links_lead_to_the_documents():
    assert sorted(METHODOLOGY_URLS) == sorted(changelog.DOCS)
    for locale, url in METHODOLOGY_URLS.items():
        assert url.startswith(REPO_BLOB), url
        assert ROOT / url.removeprefix(REPO_BLOB) == changelog.DOCS[locale]


COMPARABILITY_SECTIONS = {"ja": "## 比較の条件", "en": "## Comparability conditions"}


def _threshold_phrases(locale: str, coverage: float, half_width: float, clamp: float) -> list[str]:
    """How the documents write the gate's thresholds: percentages as the
    board prints a share, the interval's half-width to a tenth of a point."""
    if locale == "en":
        return [f"under {coverage:g}%", f"more than {half_width:.1f} points", f"over {clamp:g}%"]
    return [f"{coverage:g}% 未満", f"{half_width:.1f} ポイントを超える", f"{clamp:g}% を超える"]


def _stated(phrase: str, section: str) -> bool:
    """Whether *section* writes *phrase* with no digit or point running into
    its number, so 15% never reads as 5%."""
    return re.search(rf"(?<![\d.]){re.escape(phrase)}", section) is not None


def _comparability_section(locale: str) -> str:
    text = changelog.DOCS[locale].read_text(encoding="utf-8")
    heading = COMPARABILITY_SECTIONS[locale]
    assert f"\n{heading}\n" in text, f'{changelog.DOCS[locale].name} has no "{heading}" section'
    return text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]


def _unstated(section: str, locale: str, coverage: float, half_width: float, clamp: float) -> list[str]:
    """The thresholds *section* does not state."""
    phrases = _threshold_phrases(locale, coverage, half_width, clamp)
    return [phrase for phrase in phrases if not _stated(phrase, section)]


_CURRENT = (comparability.MIN_COVERAGE_PCT, comparability.MAX_CI_HALF_WIDTH_PP, comparability.MAX_CLAMP_PCT)


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_the_documents_state_the_gate_s_current_thresholds(locale):
    missing = _unstated(_comparability_section(locale), locale, *_CURRENT)
    assert not missing, (
        f"{changelog.DOCS[locale].name}'s comparability section must state {missing}, the thresholds in "
        "pipeline/reports/comparability.py"
    )


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_a_moved_threshold_is_not_what_the_documents_state(locale):
    section = _comparability_section(locale)
    for moved in ((75.0, 3.0, 5.0), (70.0, 2.5, 5.0), (70.0, 3.0, 4.0)):
        assert _unstated(section, locale, *moved)


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
@pytest.mark.parametrize(("stated", "stale"), [("5%", "15%"), ("70%", "170%"), ("3.0", "13.0")])
def test_a_longer_number_does_not_state_the_threshold(locale, stated, stale):
    """A document stating 15% where the gate says 5% is stale, though the
    current phrase's text is inside the stale one."""
    section = _comparability_section(locale)
    assert stated in section
    assert _unstated(section.replace(stated, stale), locale, *_CURRENT)


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_the_documents_list_one_condition_per_reason_the_gate_gives(locale):
    """A reason the board can give that the documents' table lacks is a
    condition no reader was told of."""
    orders = re.findall(r"^\| (\d+) \|", _comparability_section(locale), flags=re.MULTILINE)
    assert orders == [str(n) for n in range(1, len(get_args(comparability.ComparableReason)) + 1)]


_GRADE_CURRENT = (
    feed_quality_grade.MIN_RT_COMPLETENESS_PCT,
    feed_quality.STALE_MESSAGE_AGE_SEC,
    feed_quality_grade.MAX_STALE_POLLS_PCT,
    comparability.MAX_CLAMP_PCT,
    static_join._NEAR_UNIVERSAL_MIN,
    static_join._ARR_DELAY_SPARSE_RANGE,
)


def _arr_delay_band(locale: str, band: tuple[float, float]) -> str:
    """The prose for arr_delay's exclusive band: "some" is above 0, "half" is 0.5."""
    lo, hi = band
    if locale == "en":
        lower = "some" if lo == 0 else f"more than {lo:.0%}"
        upper = "half" if hi == 0.5 else f"{hi:.0%}"
        return f"the arrival delay on {lower} but fewer than {upper} of them"
    lower = "一部" if lo == 0 else f"{lo:.0%}超"
    upper = "半分未満" if hi == 0.5 else f"{hi:.0%}未満"
    return f"到着の遅延が報告の{lower}（{upper}）にある"


def _grade_rows(locale: str, rt, age, stale, clamp, near_universal, arr_band) -> list[str]:
    """The methodology's grade table cells for the thresholds the grade, the
    comparability gate and the RT field-coverage probe hold."""
    near = f"{near_universal:.0%}"
    if locale == "en":
        return [
            f"| Trips reported | at least {rt:g}% |",
            f"| Polls over {age:g} s | at most {stale:g}% |",
            f"| Implausible readings | at most {clamp:g}% |",
            f"| Field coverage | the stop ID and both statuses on at least {near} of reports, and "
            f"{_arr_delay_band(locale, arr_band)} |",
        ]
    return [
        f"| 便の報告率 | {rt:g}% 以上 |",
        f"| {age:g}秒を超えた取得 | {stale:g}% 以下 |",
        f"| 不自然な値の割合 | {clamp:g}% 以下 |",
        f"| 項目の充足率 | 停留所 ID と二つの状態が報告の {near} 以上にあり、{_arr_delay_band(locale, arr_band)} |",
    ]


def _unstated_grade_rows(locale: str, *thresholds) -> list[str]:
    text = changelog.DOCS[locale].read_text(encoding="utf-8")
    return [row for row in _grade_rows(locale, *thresholds) if row not in text]


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_the_documents_state_the_grade_s_current_thresholds(locale):
    missing = _unstated_grade_rows(locale, *_GRADE_CURRENT)
    assert not missing, (
        f"{changelog.DOCS[locale].name} must state {missing}, the thresholds in feed_quality_grade.py, "
        "comparability.py and static_join.py"
    )


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
@pytest.mark.parametrize(
    "moved",
    [
        (96.0, 65, 5.0, 5.0, 0.99, (0.0, 0.5)),
        (95.0, 60, 5.0, 5.0, 0.99, (0.0, 0.5)),
        (95.0, 65, 4.0, 5.0, 0.99, (0.0, 0.5)),
        (95.0, 65, 5.0, 4.0, 0.99, (0.0, 0.5)),
        (95.0, 65, 5.0, 5.0, 0.98, (0.0, 0.5)),
        (95.0, 65, 5.0, 5.0, 0.99, (0.0, 0.4)),
        (95.0, 65, 5.0, 5.0, 0.99, (0.1, 0.5)),
    ],
)
def test_a_moved_grade_threshold_is_not_what_the_documents_state(locale, moved):
    assert _unstated_grade_rows(locale, *moved)


@pytest.mark.parametrize(
    ("name", "heading"),
    [("delay-analysis.md", "## Feed-quality scorecard"), ("delay-analysis.ja.md", "## 月次フィード品質")],
)
def test_delay_analysis_points_to_the_grade_thresholds_rather_than_repeating_them(name, heading):
    """The methodology is the thresholds' one home in prose."""
    scorecard = (ROOT / "docs" / name).read_text(encoding="utf-8").split(f"\n{heading}\n", 1)[1]
    scorecard = scorecard.split("\n## ", 1)[0]
    assert "(methodology.en.md#feed-quality)" in scorecard
    assert "(methodology.md#フィードの品質)" in scorecard
    assert not any(row in scorecard for locale in changelog.DOCS for row in _grade_rows(locale, *_GRADE_CURRENT))
    assert "| Criterion |" not in scorecard


def _outage_phrase(locale: str, floor_sec: int, intervals: int) -> str:
    """How the documents write the length a gap in service must exceed to be an outage."""
    minutes = floor_sec / 60
    if locale == "en":
        return f"longer than {minutes:g} minutes and longer than {intervals} intervals"
    return f"{minutes:g}分より長く、かつ間隔の{intervals}倍より長い"


@pytest.mark.parametrize("locale", sorted(changelog.DOCS))
def test_the_documents_state_the_outage_threshold(locale):
    text = changelog.DOCS[locale].read_text(encoding="utf-8")
    phrase = _outage_phrase(locale, poll_outages.OUTAGE_FLOOR_SEC, poll_outages.OUTAGE_INTERVALS)
    assert _stated(phrase, text), f"{changelog.DOCS[locale].name} must state {phrase!r}, pipeline/poll_outages.py's"
    assert not _stated(_outage_phrase(locale, 600, poll_outages.OUTAGE_INTERVALS), text)
    assert not _stated(_outage_phrase(locale, poll_outages.OUTAGE_FLOOR_SEC, 2), text)
