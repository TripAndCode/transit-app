"""The server-side reader-facing text names the counted unit one way.

The server counterpart of the glossary guard in
``tests/frontend/i18n_glossary.test.mjs``: the same retired names, checked in
the template tables a reader sees through Ask, the council text, the digest and
the forecast, weather and performance-standard disclaimers. The unit is an
observation (観測数); the narrower patterns below name only what was retired, so
サンプルデータ, "measurement point" and an unrelated "sample" still pass.
"""

import re

import pytest

from pipeline.digest import render as digest_render
from pipeline.query import chat, formatter, meta_tools, tools
from pipeline.reports import (
    council_layout,
    experiment_layout,
    forecast,
    monitoring_layout,
    performance_standard,
    revision_layout,
    route_table_layout,
    weather,
)

_JA_RETIRED = [
    re.compile(r"観測データ\s*(数|件)"),
    re.compile(r"サンプル数|少数サンプル|サンプルが少な"),
    re.compile(r"計測(回数|記録|が少な|の平均|から)|これまでの計測"),
]
_EN_RETIRED = [
    re.compile(r"\bsamples\b", re.IGNORECASE),
    re.compile(r"\bmeasurements\b", re.IGNORECASE),
    re.compile(r"\blow sample\b", re.IGNORECASE),
    re.compile(r"\bsample counts?\b", re.IGNORECASE),
]

# 系統 is the unit counted per route code; 路線 names only the corridor (路線軸),
# the route map (路線図) and the Routes screen by its quoted name (「路線」). The
# UI's glossary guard holds the same rule with more context, because the UI
# also names the Routes screen's pages; these tables name none of them.
_JA_ROUTE_AS_UNIT = re.compile(r"路線(?![軸図」])")

# A `{samples}` placeholder is a field name, not the word a reader sees; a space
# keeps the words around it apart (観測データ{samples}件 reads 観測データ 件).
_PLACEHOLDER = re.compile(r"\{[^}]*\}")


def _by_locale_key(table):
    return [(lang, text) for (_key, lang), text in table.items()]


_VALUES = {
    "tools._LOCALES": _by_locale_key(tools._LOCALES),
    "formatter._LOCALES": _by_locale_key(formatter._LOCALES),
    "council_layout._LABELS": _by_locale_key(council_layout._LABELS),
    "monitoring_layout._LABELS": _by_locale_key(monitoring_layout._LABELS),
    "route_table_layout._LABELS": _by_locale_key(route_table_layout._LABELS),
    "experiment_layout._LABELS": _by_locale_key(experiment_layout._LABELS),
    "revision_layout._LABELS": _by_locale_key(revision_layout._LABELS),
    "digest.render._DIGEST_LOCALES": _by_locale_key(digest_render._DIGEST_LOCALES),
    "forecast._DISCLAIMER": _by_locale_key(forecast._DISCLAIMER),
    "weather._DISCLAIMER": list(weather._DISCLAIMER.items()),
    "performance_standard._DISCLAIMER": list(performance_standard._DISCLAIMER.items()),
    "meta_tools._CAPABILITY_EXAMPLES": [("ja", t) for t in meta_tools._CAPABILITY_EXAMPLES_JP.values()]
    + [("en", t) for t in meta_tools._CAPABILITY_EXAMPLES_EN.values()],
    "meta_tools._METRIC_LABELS": [
        (lang, label) for lang, pairs in meta_tools._METRIC_LABELS.items() for _k, label in pairs
    ],
}


def retired_names(lang: str, text: str) -> list[str]:
    visible = _PLACEHOLDER.sub(" ", text)
    return [p.pattern for p in (_JA_RETIRED if lang == "ja" else _EN_RETIRED) if p.search(visible)]


@pytest.mark.parametrize("table", _VALUES)
def test_no_retired_name_for_the_observation_unit(table):
    offenders = [(lang, names, text[:60]) for lang, text in _VALUES[table] if (names := retired_names(lang, text))]
    assert not offenders, f"{table} uses a retired name for the observation unit: {offenders}"


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ja", "定時率 23.6%、平均遅延 2.5分（観測データ{samples}件・停留所単位）"),
        ("ja", "※少数サンプル"),
        ("en", "{n} samples"),
        ("en", "(low sample)"),
    ],
)
def test_the_guard_catches_what_was_retired(lang, text):
    assert retired_names(lang, text)


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("ja", "サンプルデータ"),
        ("ja", "観測数 {samples}件"),
        ("en", "measurement point"),
        ("en", "a sample question"),
    ],
)
def test_the_guard_leaves_legitimate_terms_alone(lang, text):
    assert retired_names(lang, text) == []


_ROUTE_TABLES = {
    **_VALUES,
    "chat._CHAT_STRINGS": _by_locale_key(chat._CHAT_STRINGS),
}


def route_as_unit(text: str) -> bool:
    return _JA_ROUTE_AS_UNIT.search(text) is not None


@pytest.mark.parametrize("table", _ROUTE_TABLES)
def test_the_counted_unit_is_keito(table):
    offenders = [text[:60] for lang, text in _ROUTE_TABLES[table] if lang == "ja" and route_as_unit(text)]
    assert not offenders, f"{table} names the counted unit 路線 rather than 系統: {offenders}"


@pytest.mark.parametrize(
    "text",
    [
        "路線{route} の遅延サマリ",
        "{label}ランキング 上位{count}路線",
        "全{total}路線中 {shown_from}–{shown_to}件を表示",
        "'{route}' は登録されている路線コードではありません。",
        "期間を短くするか、路線を絞ってお試しください。",
        "このエージェンシーには路線が登録されていません。",
    ],
)
def test_the_unit_guard_catches_route_as_a_count(text):
    assert route_as_unit(text)


@pytest.mark.parametrize(
    "text",
    ["この事業者が走る路線軸", "路線図の上で再生します", "「路線」タブで確認できます"],
)
def test_the_unit_guard_leaves_screens_and_corridors_alone(text):
    assert not route_as_unit(text)
