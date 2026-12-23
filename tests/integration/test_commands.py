import csv
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import CommandError, call_command

from routing.models import FuelStation
from routing.services import station_index

RAW_HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


@pytest.fixture
def raw_csv(tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text(
        RAW_HEADER
        + "\n".join(
            [
                '1,PILOT #1,"I-80, EXIT 1",Chicago,IL,10,3.50',
                '1,PILOT TRAVEL CENTER #1,"I-80, EXIT 1",Chicago,IL,10,3.40',  # same id, cheaper
                "2,LOVES #2,I-35 EXIT 2,St. Louis,MO,11,3.20",
                "3,PETRO-CANADA,HWY 1,Calgary,AB,12,4.10",  # Canada: dropped
                "4,BROKEN,HWY 2,Denver,CO,13,abc",  # invalid price
                "5,ZERO,HWY 3,Denver,CO,14,0",  # invalid price
                "6,NOWHERE STOP,HWY 4,Atlantis,TX,15,3.00",  # unknown city
                "7,EVERGREEN STOP,I-65 EXIT 96,Evergreen,AL,16,3.10",  # resolved by overrides
            ]
        )
        + "\n"
    )
    return path


def test_prepare_stations(raw_csv, tmp_path):
    out = tmp_path / "out.csv"
    stdout = StringIO()
    call_command("prepare_stations", input=str(raw_csv), output=str(out), stdout=stdout)
    rows = {int(r["opis_id"]): r for r in csv.DictReader(out.open())}
    assert set(rows) == {1, 2, 7}
    assert rows[1]["price"] == "3.4000" and rows[1]["name"] == "PILOT TRAVEL CENTER #1"
    assert float(rows[2]["lat"]) == pytest.approx(38.6, abs=0.2)
    assert float(rows[7]["lat"]) == pytest.approx(31.43, abs=0.01)
    text = stdout.getvalue()
    assert "1 outside the US" in text and "2 invalid" in text and "Atlantis, TX" in text


def test_prepare_stations_missing_input(tmp_path):
    with pytest.raises(CommandError):
        call_command(
            "prepare_stations", input=str(tmp_path / "missing.csv"), output=str(tmp_path / "o.csv")
        )


def test_prepare_stations_without_overrides_file(raw_csv, tmp_path):
    out = tmp_path / "out.csv"
    call_command(
        "prepare_stations",
        input=str(raw_csv),
        output=str(out),
        overrides=str(tmp_path / "none.csv"),
        stdout=StringIO(),
    )
    assert {int(r["opis_id"]) for r in csv.DictReader(out.open())} == {1, 2}


@pytest.fixture
def geocoded_csv(raw_csv, tmp_path):
    out = tmp_path / "geo.csv"
    call_command("prepare_stations", input=str(raw_csv), output=str(out), stdout=StringIO())
    return out


@pytest.mark.django_db
def test_load_stations_is_bulk_idempotent_and_bumps_version(
    geocoded_csv, django_assert_max_num_queries
):
    with django_assert_max_num_queries(10):
        call_command("load_stations", input=str(geocoded_csv), stdout=StringIO())
    first_version = cache.get(station_index.VERSION_KEY)
    call_command("load_stations", input=str(geocoded_csv), stdout=StringIO())
    assert FuelStation.objects.count() == 3
    assert cache.get(station_index.VERSION_KEY) not in (None, first_version)
    assert len(station_index.get_index()) == 3


@pytest.mark.django_db
def test_load_stations_errors(tmp_path):
    with pytest.raises(CommandError, match="prepare_stations"):
        call_command("load_stations", input=str(tmp_path / "missing.csv"))
    bad = tmp_path / "bad.csv"
    bad.write_text("opis_id,name\nx,y\n")
    with pytest.raises(CommandError, match="Invalid row"):
        call_command("load_stations", input=str(bad))


@pytest.mark.django_db
def test_warm_index(geocoded_csv):
    call_command("load_stations", input=str(geocoded_csv), stdout=StringIO())
    out = StringIO()
    call_command("warm_index", stdout=out)
    assert "3 stations" in out.getvalue()


@pytest.mark.django_db
def test_load_stations_if_empty_skips_when_loaded(geocoded_csv):
    call_command("load_stations", input=str(geocoded_csv), stdout=StringIO())
    FuelStation.objects.filter(opis_id=1).delete()
    out = StringIO()
    call_command("load_stations", "--if-empty", input=str(geocoded_csv), stdout=out)
    assert "skipping" in out.getvalue()
    assert FuelStation.objects.count() == 2


@pytest.mark.django_db
def test_load_stations_if_empty_loads_when_empty(geocoded_csv):
    call_command("load_stations", "--if-empty", input=str(geocoded_csv), stdout=StringIO())
    assert FuelStation.objects.count() == 3


def test_gunicorn_config_warms_index(make_stations):
    import importlib.util
    from unittest import mock

    from django.conf import settings

    spec = importlib.util.spec_from_file_location(
        "gconf", settings.BASE_DIR / "docker/gunicorn.conf.py"
    )
    gconf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gconf)
    worker = mock.Mock()
    gconf.post_worker_init(worker)  # no stations yet
    worker.log.warning.assert_called_once()
    from tests.integration.test_api import CHI, DEN

    make_stations(CHI, DEN, [(0.0, 3.0)])
    gconf.post_worker_init(worker)
    worker.log.info.assert_called_once()
