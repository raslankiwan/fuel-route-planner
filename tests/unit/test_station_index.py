import pytest
from django.core.cache import cache

from routing.services import station_index
from routing.services.errors import StationDataMissing

A, B = (41.0, -100.0), (41.0, -96.0)


def test_loads_with_exactly_one_query(make_stations, django_assert_num_queries):
    make_stations(A, B, [(0.0, 3.0), (0.5, 3.2)])
    with django_assert_num_queries(1):
        idx = station_index.get_index()
    assert len(idx) == 2
    assert idx.details(0)["name"].startswith("STATION")
    with django_assert_num_queries(0):
        assert station_index.get_index() is idx


def test_rebuilds_when_version_changes(make_stations, django_assert_num_queries):
    make_stations(A, B, [(0.0, 3.0)])
    first = station_index.get_index()
    cache.set(station_index.VERSION_KEY, "new-version", None)
    with django_assert_num_queries(1):
        second = station_index.get_index()
    assert second is not first and second.version == "new-version"


@pytest.mark.django_db
def test_empty_table_raises():
    with pytest.raises(StationDataMissing):
        station_index.get_index()


@pytest.mark.django_db
def test_csv_source_needs_no_database(settings, django_assert_num_queries):
    settings.STATIONS_SOURCE = "csv"
    with django_assert_num_queries(0):
        idx = station_index.get_index()
    assert len(idx) == 6626 and idx.version == station_index.CSV_VERSION
    assert station_index.get_index() is idx
