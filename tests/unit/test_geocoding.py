import pytest

from routing.services.errors import LocationError
from routing.services.geocoding import resolve


def test_city_state():
    loc = resolve("chicago,  il")
    assert loc.label == "Chicago, IL"
    assert loc.as_dict()["query"] == "chicago,  il"


def test_saint_abbreviation():
    assert resolve("St. Louis, MO").label == "Saint Louis, MO"


def test_coordinates_as_text_and_object():
    assert resolve("41.8858,-87.6181").label == "Chicago, IL"
    assert resolve({"lat": 41.95, "lon": -87.75}).label.startswith("near ")


@pytest.mark.parametrize(
    "value,message",
    [
        ("Atlantis, ZZ", "Unknown US city"),
        ("Chicago", 'Use "City, ST"'),
        (", IL", 'Use "City, ST"'),
        ("Chicago, Illinois", 'Use "City, ST"'),
        ("48.8566,2.3522", "not inside the USA"),  # Paris
        (
            {"lat": 25.6866, "lon": -100.3161},
            "not inside the USA",
        ),  # Monterrey, MX: in the box, far from US cities
        ({"lat": 95, "lon": 0}, "out of range"),
        ({"lat": "x", "lon": 1}, "must be numbers"),
        ({"latitude": 1}, "A location is"),
        (42, "A location is"),
    ],
)
def test_invalid_locations(value, message):
    with pytest.raises(LocationError) as exc:
        resolve(value)
    assert message in exc.value.message


def test_serializer_field_round_trip():
    from routing.serializers import LocationField

    loc = resolve("Denver, CO")
    assert LocationField().to_representation(loc)["label"] == "Denver, CO"
