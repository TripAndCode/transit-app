"""When a day's digest is to be sent, without a database."""

from datetime import date

import pytest

from pipeline.delivery.run import digest_unsettled
from pipeline.digest.models import AgencySection, DigestData

DAY = date(2026, 4, 2)
TODAY = date(2026, 4, 3)


def _section(source: str | None = "archive", *, is_stale: bool = False) -> AgencySection:
    has_data = source is not None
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
        source=source,
    )


def _data(*sections: AgencySection, day=DAY, known=True) -> DigestData:
    return DigestData(day, 4.0, list(sections), known, network_samples=3400)


@pytest.mark.parametrize(
    "data",
    [
        _data(_section()),
        _data(_section(), _section(None)),
    ],
)
def test_a_day_read_from_the_archive_is_sent(data):
    """An agency that recorded no day, a dead feed or a day without
    service, is labelled in the text and waits for nothing."""
    assert digest_unsettled(data, TODAY) is None


@pytest.mark.parametrize(
    "data, reason",
    [
        (_data(_section(), day=TODAY), "has not ended"),
        (_data(_section(), day=date(2026, 4, 9)), "has not ended"),
        (_data(_section(), _section("live")), "not yet read from the archive"),
        (_data(_section("unknown")), "not yet read from the archive"),
        (_data(_section(), _section(None), known=False), "could not be checked"),
        (_data(_section(), _section(None, is_stale=True)), "lag for 1 agencies"),
        (_data(_section(None)), "no agency has recorded the day"),
        (_data(), "no agency has recorded the day"),
    ],
)
def test_an_unsettled_day_says_why(data, reason):
    assert reason in (digest_unsettled(data, TODAY) or "")


@pytest.mark.parametrize(
    "data",
    [
        _data(_section("live")),
        _data(_section(), _section(None, is_stale=True)),
        _data(_section(None), known=False),
        _data(),
    ],
)
def test_the_final_run_sends_what_there_is(data):
    assert digest_unsettled(data, TODAY, final=True) is None


def test_the_final_run_never_sends_a_day_not_yet_over():
    assert "has not ended" in (digest_unsettled(_data(_section(), day=TODAY), TODAY, final=True) or "")
