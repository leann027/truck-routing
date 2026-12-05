import http.client
import io
import json
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import pytest

from fakes import FIXTURES, FailingBody, fake_urlopen
from routing.providers import ProviderError, weather

CHICAGO_CELL = (41.9, -87.6)
DENVER_CELL = (39.7, -105.0)
START = datetime(2026, 12, 7, 14, tzinfo=timezone.utc)
END = datetime(2026, 12, 7, 17, tzinfo=timezone.utc)


def test_forecast_gives_wind_rain_plus_showers_and_snow_per_cell_and_utc_hour(monkeypatch):
    monkeypatch.setattr(weather, "urlopen", fake_urlopen("open_meteo_two_cells.json", calls=[]))

    hourly = weather.forecast([CHICAGO_CELL, DENVER_CELL], START, END)

    # Fixture edited by hand: Chicago 15Z rain 0.12 + showers 0.05; Denver 16Z wind 36.4, snow 1.3.
    assert hourly[CHICAGO_CELL][datetime(2026, 12, 7, 15, tzinfo=timezone.utc)] == pytest.approx((8.7, 0.17, 0.0))
    assert hourly[DENVER_CELL][datetime(2026, 12, 7, 16, tzinfo=timezone.utc)] == pytest.approx((36.4, 0.0, 1.3))


def test_forecast_asks_for_us_units_in_utc_for_the_trip_window(monkeypatch):
    calls = []
    monkeypatch.setattr(weather, "urlopen", fake_urlopen("open_meteo_two_cells.json", calls=calls))

    chicago = ZoneInfo("America/Chicago")
    weather.forecast([CHICAGO_CELL, DENVER_CELL], START.astimezone(chicago), END.astimezone(chicago))

    form = parse_qs(calls[0])
    assert form["hourly"] == ["wind_speed_10m,rain,showers,snowfall"]  # rain + showers, never precipitation
    assert form["latitude"] == ["41.9,39.7"]
    assert form["longitude"] == ["-87.6,-105.0"]
    assert form["wind_speed_unit"] == ["mph"]
    assert form["precipitation_unit"] == ["inch"]
    assert form["timezone"] == ["GMT"]
    assert form["start_hour"] == ["2026-12-07T14:00"]
    assert form["end_hour"] == ["2026-12-07T17:00"]


def test_forecast_for_a_single_cell_reads_the_object_open_meteo_returns(monkeypatch):
    chicago_answer = json.loads((FIXTURES / "open_meteo_two_cells.json").read_text())[0]  # one point: no list
    monkeypatch.setattr(weather, "urlopen", fake_urlopen(chicago_answer, calls=[]))

    hourly = weather.forecast([CHICAGO_CELL], START, END)

    assert hourly[CHICAGO_CELL][datetime(2026, 12, 7, 15, tzinfo=timezone.utc)] == pytest.approx((8.7, 0.17, 0.0))


@pytest.mark.parametrize("failure", [
    HTTPError("https://api.open-meteo.com/v1/forecast", 400, "Bad Request", {}, None),
    URLError("Name or service not known"),
    TimeoutError("timed out"),
])
def test_a_failed_forecast_request_raises_provider_error(monkeypatch, failure):
    def urlopen(request, timeout=None):
        raise failure

    monkeypatch.setattr(weather, "urlopen", urlopen)

    with pytest.raises(ProviderError):
        weather.forecast([CHICAGO_CELL], START, END)


def test_a_forecast_error_answer_is_logged_with_its_status_and_reason(monkeypatch, caplog):
    reason = b'{"error": true, "reason": "Daily API request limit exceeded. Please try again tomorrow."}'

    def urlopen(request, timeout=None):
        raise HTTPError(weather.FORECAST_URL, 429, "Too Many Requests", {}, io.BytesIO(reason))

    monkeypatch.setattr(weather, "urlopen", urlopen)

    with pytest.raises(ProviderError):
        weather.forecast([CHICAGO_CELL], START, END)
    assert "429" in caplog.text
    assert "Daily API request limit exceeded" in caplog.text


@pytest.mark.parametrize("body", [
    io.BytesIO(b"<html>502 Bad Gateway</html>"),
    FailingBody(ConnectionResetError("Connection reset by peer")),
    FailingBody(http.client.IncompleteRead(b'[{"hourly": ')),
])
def test_a_forecast_that_cannot_be_read_as_json_raises_provider_error(monkeypatch, body):
    monkeypatch.setattr(weather, "urlopen", lambda request, timeout=None: body)

    with pytest.raises(ProviderError):
        weather.forecast([CHICAGO_CELL], START, END)


def test_the_window_reaches_the_hour_a_late_eta_rounds_to(monkeypatch):
    calls = []
    monkeypatch.setattr(weather, "urlopen", fake_urlopen("open_meteo_two_cells.json", calls=calls))

    weather.forecast([CHICAGO_CELL], START, datetime(2026, 12, 7, 17, 40, tzinfo=timezone.utc))

    # An ETA of 17:40 reads the 18:00 forecast; Open-Meteo stops at 17:00 for end_hour=17:40.
    assert parse_qs(calls[0])["end_hour"] == ["2026-12-07T18:00"]
