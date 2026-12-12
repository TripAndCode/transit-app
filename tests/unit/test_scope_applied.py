import pytest

from api.routers.reports import _REPORT_TYPES, report_scope_applied
from api.scope_applied import SCOPE_FIELDS, scope_applied


def test_scope_applied_names_every_field():
    applied = scope_applied("from", "to")
    assert list(applied) == list(SCOPE_FIELDS)
    assert applied["from"] and applied["to"]
    assert not any(applied[f] for f in SCOPE_FIELDS if f not in ("from", "to"))


def test_scope_applied_rejects_a_typo():
    with pytest.raises(ValueError):
        scope_applied("form")


def test_every_report_type_declares_its_scope():
    for report_type in _REPORT_TYPES:
        applied = report_scope_applied(report_type)
        assert set(applied) == set(SCOPE_FIELDS)
        assert applied["hour"] is False  # no aggregate serves hour yet
        assert applied["stop"] is False and applied["dir"] is False


def test_tolerances_are_applied_only_where_the_report_has_them():
    assert report_scope_applied("on_time")["late"] and report_scope_applied("on_time")["early"]
    # worst_5min's late cutoff is its own over-5-min threshold, not the scope's on-time tolerance.
    assert not report_scope_applied("worst_5min")["late"] and not report_scope_applied("worst_5min")["early"]
    assert report_scope_applied("council_summary")["late"]
    # The table's on-time column follows the scope; its over-5-min share keeps its own cutoff.
    assert report_scope_applied("route_table")["late"] and report_scope_applied("route_table")["early"]
    assert not report_scope_applied("ranking")["late"]


def test_reports_that_override_a_field_say_so():
    assert not report_scope_applied("compare_ranking")["dow"]
    assert not report_scope_applied("compare_ranking")["service"]
    assert not report_scope_applied("dwell_run")["time_band"]
    assert report_scope_applied("ranking")["service"]


def test_the_route_list_follows_the_weekday_and_service_filters():
    assert report_scope_applied("route_delay")["dow"]
    assert report_scope_applied("route_delay")["service"]
    assert report_scope_applied("route_delay")["time_band"]


def test_single_route_endpoints_agree_on_routes():
    from api.routers.map import _ROUTE_TRIPS_SCOPE
    from api.routers.reports import _DELAY_RECORD_SCOPE, _FORECAST_HEATMAP_SCOPE

    # Each draws one selected route.
    assert _ROUTE_TRIPS_SCOPE["routes"] is True
    assert _FORECAST_HEATMAP_SCOPE["routes"] is True
    # The delay record reads the one day its own `date` names, not the scope's range.
    assert {f for f, on in _DELAY_RECORD_SCOPE.items() if on} == {"routes"}


def test_council_delivered_figures_honour_only_the_dates():
    from api.routers.reports import _COUNCIL_DELIVERED_SCOPE

    assert {f for f, on in _COUNCIL_DELIVERED_SCOPE.items() if on} == {"from", "to"}
    # The on-time figures beside them still honour the whole filter.
    assert report_scope_applied("council_summary")["routes"]
