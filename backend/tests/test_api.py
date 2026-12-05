import json
from datetime import date, datetime, time, timedelta

import pytest
from django.test import Client

from fakes import fake_urlopen, serve_chicago_denver
from routing.providers import here


@pytest.fixture
def chicago_denver(monkeypatch):
    serve_chicago_denver(monkeypatch)


def trip(**changes):
    """A valid request; the departure is two days ahead at 08:00 so the test never ages out of the 14-day window."""
    departure = datetime.combine(date.today() + timedelta(days=2), time(8, 0))
    body = {"origin": "Chicago", "destination": "Denver", "departure": departure.isoformat(timespec="minutes"),
            "load_lb": 45_000, "interval_mi": 50}
    return {**body, **changes}


def post_plan(body):
    data = body if isinstance(body, str) else json.dumps(body)
    return Client().post("/api/plan", data=data, content_type="application/json")


def test_a_valid_trip_returns_the_plan(chicago_denver):
    response = post_plan(trip())

    assert response.status_code == 200
    result = response.json()
    assert len(result["routes"]) == 3
    assert result["recommended"] == 0
    assert result["postpone"] is False
    assert result["heatmap"]["type"] == "FeatureCollection"


@pytest.mark.parametrize("body, word", [
    ("not json", "JSON"),
    ({k: v for k, v in trip().items() if k != "origin"}, "origin"),
    (trip(load_lb=-1), "Load"),
    (trip(load_lb=80_001), "Load"),
    (trip(load_lb="heavy"), "Load"),
    (trip(interval_mi=15), "interval"),
    (trip(origin=" chicago ", destination="Chicago"), "different"),
    (trip(departure="next monday"), "Departure"),
    (trip(origin="A" * 201), "200"),  # never sent to HERE nor echoed back in an error
])
def test_an_invalid_trip_is_rejected_before_calling_any_provider(body, word):
    # No provider is faked here: a call to HERE or Open-Meteo would fail the test (see conftest).
    response = post_plan(body)

    assert response.status_code == 400
    assert word in response.json()["error"]


@pytest.mark.parametrize("days_ahead", [-2, 16])  # a day of margin: the host's date may differ from Chicago's
def test_a_departure_outside_now_to_14_days_ahead_is_rejected(chicago_denver, days_ahead):
    departure = datetime.combine(date.today() + timedelta(days=days_ahead), time(8, 0))

    response = post_plan(trip(departure=departure.isoformat(timespec="minutes")))

    assert response.status_code == 400
    assert "Departure" in response.json()["error"]


def test_a_provider_failure_returns_502_with_its_message(monkeypatch):
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_geocode_empty.json", calls=[]))

    response = post_plan(trip(origin="Nowhere"))

    assert response.status_code == 502
    assert response.json()["error"] == "No place found for 'Nowhere'"


def test_only_post_is_allowed():
    response = Client().get("/api/plan")

    assert response.status_code == 405


def test_two_names_for_the_same_place_are_rejected(monkeypatch):
    chicago = "here_geocode_chicago.json"
    monkeypatch.setattr(here, "urlopen", fake_urlopen(chicago, chicago, calls=[]))  # no routing answer to give

    response = post_plan(trip(origin="Chicago", destination="Chicago, IL"))

    assert response.status_code == 400
    assert "same place" in response.json()["error"]


def test_health_answers_ok_without_calling_any_provider():
    response = Client().get("/health")

    assert response.status_code == 200


def test_health_answers_the_container_check_on_127_0_0_1_whatever_hosts_are_configured():
    response = Client().get("/health", HTTP_HOST="127.0.0.1:8000")

    assert response.status_code == 200
