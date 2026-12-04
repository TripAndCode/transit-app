"""The monthly council report's period and message, without a database."""

from datetime import date

import pytest

from pipeline.delivery.council import message_body, month_bounds, previous_month


@pytest.mark.parametrize(
    "today, expected",
    [
        (date(2026, 12, 2), (date(2026, 11, 1), date(2026, 11, 30))),
        (date(2027, 1, 1), (date(2026, 12, 1), date(2026, 12, 31))),
        (date(2028, 3, 31), (date(2028, 2, 1), date(2028, 2, 29))),
    ],
)
def test_the_previous_calendar_month(today, expected):
    assert previous_month(today) == expected


def test_a_named_month():
    assert month_bounds("2026-02") == (date(2026, 2, 1), date(2026, 2, 28))
    assert month_bounds("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    with pytest.raises(ValueError):
        month_bounds("2026-13")


@pytest.mark.parametrize("locale, method_label", [("ja", "算出方法: 2026.11.22"), ("en", "Method version: 2026.11.22")])
def test_the_message_names_its_stamp_and_basis(monkeypatch, locale, method_label):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://transit.example.test/")
    body = message_body(
        agency="広島電鉄",
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
        method="2026.11.22",
        snapshot_id="AbCdEfGhIjKlMnOpQrStUv",
        locale=locale,
    )
    assert method_label in body
    assert "AbCdEfGhIjKlMnOpQrStUv" in body
    assert "https://transit.example.test/s/AbCdEfGhIjKlMnOpQrStUv" in body
    assert "2026-11-01" in body and "2026-11-30" in body
    assert "definitions" in body


def test_a_local_address_is_not_linked(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://localhost:8000")
    body = message_body(
        agency="A", first=date(2026, 11, 1), last=date(2026, 11, 30), method="m", snapshot_id="S" * 22, locale="ja"
    )
    assert "localhost" not in body
    assert "S" * 22 in body
