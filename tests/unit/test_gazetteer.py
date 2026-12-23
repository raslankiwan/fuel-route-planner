import pytest

from routing.services.gazetteer import Gazetteer, Place, get_gazetteer, normalize_city


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("  St. Louis ", "saint louis"),
        ("Ft Worth", "fort worth"),
        ("Mt. Vernon", "mount vernon"),
        ("Ste Genevieve", "sainte genevieve"),
        ("Winston-Salem", "winston salem"),
        ("O'Fallon", "ofallon"),
    ],
)
def test_normalize_city(raw, expected):
    assert normalize_city(raw) == expected


@pytest.fixture
def small():
    return Gazetteer(
        [
            Place("Springfield", "IL", 39.8, -89.6),
            Place("Springfield", "IL", 0.0, 0.0),  # duplicate name in the same state: first wins
            Place("Springfield", "MO", 37.2, -93.3),
            Place("Spring", "TX", 30.1, -95.4),
            Place("Austin", "TX", 30.3, -97.7),
        ]
    )


def test_lookup_is_case_and_space_insensitive(small):
    assert small.lookup(" springfield ", "il").lat == 39.8
    assert small.lookup("Nowhere", "IL") is None


def test_search_prefix_state_filter_and_limit(small):
    assert [p.label for p in small.search("spring")] == [
        "Spring, TX",
        "Springfield, IL",
        "Springfield, MO",
    ]
    assert [p.label for p in small.search("springf, m")] == ["Springfield, MO"]
    assert len(small.search("spr", limit=1)) == 1
    assert small.search("  ") == []
    assert small.search("zzz") == []


def test_nearest(small):
    place, miles = small.nearest(30.3, -97.71)
    assert place.label == "Austin, TX" and miles < 1


def test_real_list_loads_once():
    g = get_gazetteer()
    assert g is get_gazetteer()
    assert g.lookup("Chicago", "IL") is not None
    assert len(g.places) > 29000
