"""The place rule on its own: which names and distances make one place, and
that a place's id and name follow from its members alone."""

import pytest

from pipeline import stop_places
from pipeline.stop_places import Stop, build_places, components, linked, place_id, place_keys, place_name


def _keys(name: str):
    return place_keys(name)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("紙屋町", "紙屋町"),
        ("商工センター一丁目", "商工センター１丁目"),
        ("柳ケ迫", "柳ヶ迫"),
        ("ジアウトレット広島", "ジ アウトレット 広島"),
        ("己斐「宮島街道」", "西広島駅・己斐"),
        ("広島駅（2番のりば）", "広島駅"),
        ("広島駅3番のりば", "広島駅"),
        ("県庁前", "県庁"),
    ],
)
def test_one_name_spelt_two_ways_shares_a_primary_key(a, b):
    assert _keys(a).primary & _keys(b).primary
    assert linked(_keys(a), _keys(b), stop_places.SAME_NAME_RADIUS_M)


@pytest.mark.parametrize(
    ("a", "b"),
    [("郵便局前", "高陽郵便局前"), ("大学病院入口", "大学病院前"), ("広島北インター", "広島北インター入口")],
)
def test_a_name_inside_another_links_only_within_the_similar_name_radius(a, b):
    assert not _keys(a).primary & _keys(b).primary
    assert linked(_keys(a), _keys(b), stop_places.SIMILAR_NAME_RADIUS_M)
    assert not linked(_keys(a), _keys(b), stop_places.SIMILAR_NAME_RADIUS_M + 1)


@pytest.mark.parametrize(
    ("a", "b"),
    [("八丁堀", "立町"), ("横川3丁目", "横川駅前"), ("上勝木", "下勝木勝木台団地"), ("広島", "広島バスセンター")],
)
def test_unrelated_names_never_link_however_close(a, b):
    assert not linked(_keys(a), _keys(b), 0)


def test_same_names_beyond_the_same_name_radius_are_two_places():
    assert not linked(_keys("紙屋町"), _keys("紙屋町"), stop_places.SAME_NAME_RADIUS_M + 1)


def test_bracketed_text_joins_by_containment_but_not_by_name():
    # A generic word in brackets must not join two stops 300 m apart.
    a, b = _keys("可部駅（南口）"), _keys("三入（南口）")
    assert not linked(a, b, stop_places.SAME_NAME_RADIUS_M)
    assert linked(_keys("己斐「西広島駅」"), _keys("西広島駅"), stop_places.SIMILAR_NAME_RADIUS_M)


def test_an_unnamed_stop_matches_nothing_even_another_unnamed_one():
    a, b = _keys("unnamed:1:S1"), _keys("unnamed:1:S10")
    assert not linked(a, b, 0)
    assert linked(a, a, 0)


def test_components_ignore_the_order_of_links():
    links = [(4, 2), (0, 1), (2, 3)]
    assert components(6, links) == components(6, list(reversed(links))) == [[0, 1], [2, 3, 4], [5]]


def test_a_place_id_is_its_lowest_members_and_url_safe():
    assert place_id(1, "50020 1") == place_id(1, "50020 1")
    assert place_id(1, "50020 1") != place_id(2, "50020 1")
    assert len(place_id(1, "x")) == stop_places.PLACE_ID_HEX_DIGITS
    assert place_id(1, "x").isalnum()


def _stop(agency: int, stop_id: str, name: str | None, lat: float = 34.39, lon: float = 132.45) -> Stop:
    key = name if name else f"unnamed:{agency}:{stop_id}"
    return Stop(agency, stop_id, key, name, lat, lon)


def test_the_name_most_members_carry_names_the_place():
    stops = [_stop(1, "a", "高陽郵便局前"), _stop(2, "b", "郵便局前"), _stop(2, "c", "郵便局前")]
    assert place_name(stops) == "郵便局前"
    assert place_name([_stop(1, "a", "BB"), _stop(1, "b", "A")]) == "A"
    assert place_name([_stop(1, "a", None)]) is None


def test_every_stop_gets_a_place_and_the_id_follows_the_lowest_member():
    stops = [_stop(1, "a", "紙屋町"), _stop(1, "b", "八丁堀"), _stop(2, "c", "紙屋町")]
    places = build_places(stops, [(0, 2, 40.0), (0, 1, 40.0), (1, 2, 40.0)])
    assert [p.members for p in places] == [((1, "a"), (2, "c")), ((1, "b"),)]
    assert places[0].place_id == place_id(1, "a")
    # A platform that sorts above the lowest member joins without moving the id.
    grown = build_places([*stops, _stop(3, "d", "紙屋町")], [(0, 2, 40.0), (2, 3, 40.0)])
    assert grown[0].place_id == places[0].place_id


def test_the_digest_moves_with_a_stop_and_with_the_rule(monkeypatch):
    stops = [_stop(1, "a", "紙屋町")]
    first = stop_places.inputs_digest(stops)
    assert stop_places.inputs_digest(stops) == first
    assert stop_places.inputs_digest([_stop(1, "a", "紙屋町", lat=34.4)]) != first
    monkeypatch.setattr(stop_places, "SIMILAR_NAME_RADIUS_M", 60)
    assert stop_places.inputs_digest(stops) != first
