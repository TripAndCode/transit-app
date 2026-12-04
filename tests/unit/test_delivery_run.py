"""When a day's digest counts as the day's figures, without a database."""

from datetime import date

import pytest

from pipeline.delivery.run import digest_unsettled
from pipeline.digest.models import AgencySection, DigestData

DAY = date(2026, 4, 2)
TODAY = date(2026, 4, 3)


def _section(*, has_data=True, is_stale=False) -> AgencySection:
    return AgencySection(
        1,
        "広島電鉄",
        has_data,
        4.0 if has_data else None,
        2.5,
        1.5,
        [],
        3400,
        12,
        is_stale,
        samples=3400 if has_data else 0,
        baseline_samples=3000 if has_data else 0,
    )


def _data(*sections: AgencySection, day=DAY, known=True, network=4.0) -> DigestData:
    return DigestData(DAY if day is None else day, network, list(sections), known, network_samples=3400)


def test_a_settled_day():
    assert digest_unsettled(_data(_section()), TODAY) is None


@pytest.mark.parametrize(
    "data, reason",
    [
        (_data(_section(), day=TODAY), "has not ended"),
        (_data(_section(), day=date(2026, 4, 9)), "has not ended"),
        (_data(_section(), known=False), "could not be checked"),
        (_data(_section(), _section(is_stale=True)), "lag for 1 agencies"),
        (_data(_section(), _section(has_data=False)), "1 agencies have no figures"),
        (_data(network=None), "no agency has figures"),
    ],
)
def test_an_unsettled_day_says_why(data, reason):
    assert reason in (digest_unsettled(data, TODAY) or "")


@pytest.mark.parametrize(
    "data",
    [
        _data(_section(), known=False),
        _data(_section(), _section(is_stale=True)),
        _data(_section(), _section(has_data=False)),
        _data(network=None),
    ],
)
def test_the_final_run_sends_what_there_is(data):
    assert digest_unsettled(data, TODAY, final=True) is None


def test_the_final_run_never_sends_a_day_not_yet_over():
    assert "has not ended" in (digest_unsettled(_data(_section(), day=TODAY), TODAY, final=True) or "")
