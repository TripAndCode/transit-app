"""The route order coverage lists routes in: numeric codes by value, then the
rest as text, whatever characters a feed's codes carry."""

from pipeline.ridership_coverage import _route_order


def test_numeric_codes_sort_by_value_and_a_circled_digit_sorts_as_text():
    assert sorted(["10", "①", "2", "A"], key=_route_order) == ["2", "10", "A", "①"]
