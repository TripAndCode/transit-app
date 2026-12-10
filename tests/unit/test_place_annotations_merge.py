"""Marks equal in every field but the operator merge across operators."""

from datetime import date

from pipeline.reports.annotations import Annotation
from pipeline.reports.place_annotations import merge_across_agencies

_D = date(2026, 8, 6)


def _rain(mm: float) -> Annotation:
    return Annotation("weather_extreme", _D, _D, value=mm)


def test_the_same_mark_of_two_operators_is_one_item_naming_both():
    items = merge_across_agencies({2: [(_rain(32.5), ())], 1: [(_rain(32.5), ())]})
    assert [(i.annotation.value, i.agency_ids) for i in items] == [(32.5, (1, 2))]


def test_different_values_stay_two_items_each_with_its_operator():
    items = merge_across_agencies({1: [(_rain(32.5), ())], 2: [(_rain(21.0), ())]})
    assert sorted((i.annotation.value, i.agency_ids) for i in items) == [(21.0, (2,)), (32.5, (1,))]


def test_the_routes_a_mark_names_keep_it_apart_and_shared_marks_belong_to_none():
    holiday = Annotation("holiday", _D, _D, title="山の日")
    items = merge_across_agencies(
        {1: [(_rain(20.0), ("R1",))], 2: [(_rain(20.0), ("R2",))]},
        shared=[holiday],
    )
    assert [(i.annotation.kind, i.agency_ids, i.routes) for i in items] == [
        ("holiday", (), ()),
        ("weather_extreme", (1,), ("R1",)),
        ("weather_extreme", (2,), ("R2",)),
    ]
