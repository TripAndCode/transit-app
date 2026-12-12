from api.routers.reports import _REPORT_CSV_COLUMNS


def test_compare_ranking_weekend_header_names_the_weekend_and_holiday_day_type():
    """compare_ranking splits days by the agency's day types, so its weekend
    column is 土日祝: a weekday public holiday is counted there."""
    assert _REPORT_CSV_COLUMNS["compare_ranking"][1:3] == ["平日(分)", "土日祝(分)"]


def test_the_route_list_exports_the_ranking_columns():
    """Its second column names the service filter the rows were computed under."""
    assert _REPORT_CSV_COLUMNS["route_delay"] == _REPORT_CSV_COLUMNS["ranking"]
