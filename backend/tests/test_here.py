import http.client
import io
import json
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import flexpolyline
import pytest

from fakes import FIXTURES, FailingBody, fake_urlopen
from routing.providers import ProviderError, here

CHICAGO = (41.88425, -87.63245)
DENVER = (39.74001, -104.99202)
MONDAY_8AM_CHICAGO = datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("America/Chicago"))


def test_geocode_returns_position_label_and_time_zone(monkeypatch):
    calls = []
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_geocode_chicago.json", calls=calls))

    place = here.geocode("Chicago")

    assert place == (41.88425, -87.63245, "Chicago, IL, United States", "America/Chicago")
    params = parse_qs(urlparse(calls[0]).query)
    assert params["q"] == ["Chicago"]
    assert params["show"] == ["tz"]


def test_geocode_without_results_raises_provider_error(monkeypatch):
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_geocode_empty.json", calls=[]))

    with pytest.raises(ProviderError, match="Nowhere"):
        here.geocode("Nowhere")


def test_routes_asks_for_three_truck_routes_with_spans_from_the_local_departure(monkeypatch):
    calls = []
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_routes_chicago_denver.json", calls=calls))

    here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    params = parse_qs(urlparse(calls[0]).query)
    assert params["transportMode"] == ["truck"]
    assert params["origin"] == ["41.88425,-87.63245"]
    assert params["destination"] == ["39.74001,-104.99202"]
    assert params["alternatives"] == ["2"]
    assert params["return"] == ["polyline,summary"]
    assert params["spans"] == ["names,length,duration"]
    assert params["departureTime"] == ["2026-12-07T08:00:00-06:00"]


@pytest.mark.parametrize("load_lb, gross_kg", [
    (45_000, "35380"),  # 45,000 + 33,000 tare = 78,000 lb
    (60_000, "36287"),  # 93,000 lb capped at the 80,000 lb federal limit
])
def test_routes_sends_load_plus_tare_as_gross_weight_in_kg(monkeypatch, load_lb, gross_kg):
    calls = []
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_routes_chicago_denver.json", calls=calls))

    here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=load_lb)

    assert parse_qs(urlparse(calls[0]).query)["vehicle[grossWeight]"] == [gross_kg]


def test_routes_returns_each_route_with_its_travel_time(monkeypatch):
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_routes_chicago_denver.json", calls=[]))

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert [route.duration_s for route in found] == [53177, 61515, 66945]


def test_each_route_runs_from_origin_to_destination_with_elapsed_seconds_per_point(monkeypatch):
    monkeypatch.setattr(here, "urlopen", fake_urlopen("here_routes_chicago_denver.json", calls=[]))

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    for route in found:
        assert route.points[0] == pytest.approx(CHICAGO, abs=1e-4)
        assert route.points[-1] == pytest.approx(DENVER, abs=1e-4)
        assert len(route.cum_seconds) == len(route.points)
        assert route.cum_seconds[0] == 0
        assert route.cum_seconds[-1] == pytest.approx(route.duration_s)
        assert all(a <= b for a, b in zip(route.cum_seconds, route.cum_seconds[1:]))


def test_span_time_is_spread_over_its_points_by_distance(monkeypatch):
    # Along a meridian distance is proportional to latitude: span 1 has legs of 0.01 and 0.03 deg (1:3).
    polyline = "BFgwk0H_nriTw-BAw7FAw-BA"  # (40.00,-100) (40.01,-100) (40.04,-100) (40.05,-100)
    response = {"routes": [{"sections": [{
        "summary": {"duration": 130},
        "polyline": polyline,
        "spans": [{"offset": 0, "duration": 100}, {"offset": 2, "duration": 30}],
    }]}]}
    no_toll_free_routes = {"routes": []}
    monkeypatch.setattr(here, "urlopen", fake_urlopen(response, no_toll_free_routes, calls=[]))

    [route] = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert route.cum_seconds == pytest.approx([0, 25, 100, 130])


def test_a_span_whose_points_do_not_move_still_counts_its_time(monkeypatch):
    polyline = "BFgwk0H_nriTAAw-BA"  # (40.00,-100) (40.00,-100) (40.01,-100)
    response = {"routes": [{"sections": [{
        "summary": {"duration": 30},
        "polyline": polyline,
        "spans": [{"offset": 0, "duration": 10}, {"offset": 1, "duration": 20}],
    }]}]}
    no_toll_free_routes = {"routes": []}
    monkeypatch.setattr(here, "urlopen", fake_urlopen(response, no_toll_free_routes, calls=[]))

    [route] = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert route.cum_seconds == pytest.approx([0, 10, 30])


def test_fewer_than_three_routes_triggers_one_toll_free_request_without_duplicates(monkeypatch):
    a, b, c = json.loads((FIXTURES / "here_routes_chicago_denver.json").read_text())["routes"]
    calls = []
    monkeypatch.setattr(here, "urlopen", fake_urlopen({"routes": [a, b]}, {"routes": [b, c]}, calls=calls))

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert [route.duration_s for route in found] == [53177, 61515, 66945]
    assert len(calls) == 2
    assert "avoid[features]" not in parse_qs(urlparse(calls[0]).query)
    assert parse_qs(urlparse(calls[1]).query)["avoid[features]"] == ["tollRoad"]


def test_no_truck_route_at_all_raises_provider_error_without_a_toll_free_request(monkeypatch):
    # Avoiding tolls only narrows the search: if no route exists, a toll-free one cannot either.
    no_routes = {"routes": []}
    calls = []
    monkeypatch.setattr(here, "urlopen", fake_urlopen(no_routes, no_routes, calls=calls))

    with pytest.raises(ProviderError, match="No truck route"):
        here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)
    assert len(calls) == 1


@pytest.mark.parametrize("failure", [
    HTTPError("https://router.hereapi.com/v8/routes?apiKey=secret-key", 401, "Unauthorized", {}, None),
    URLError("Name or service not known"),
    TimeoutError("timed out"),
])
def test_a_failed_request_raises_provider_error_without_the_key(monkeypatch, failure):
    monkeypatch.setenv("HERE_API_KEY", "secret-key")

    def urlopen(url, timeout=None):
        raise failure

    monkeypatch.setattr(here, "urlopen", urlopen)

    with pytest.raises(ProviderError) as error:
        here.geocode("Chicago")
    assert "secret-key" not in str(error.value)


@pytest.mark.parametrize("body", [
    io.BytesIO(b"<html>502 Bad Gateway</html>"),  # a proxy answering 200 with HTML
    FailingBody(ConnectionResetError("Connection reset by peer")),
    FailingBody(http.client.IncompleteRead(b'{"items": [')),
])
def test_a_response_that_cannot_be_read_as_json_raises_provider_error(monkeypatch, body):
    monkeypatch.setattr(here, "urlopen", lambda url, timeout=None: body)

    with pytest.raises(ProviderError):
        here.geocode("Chicago")


def test_a_failed_toll_free_request_keeps_the_routes_already_found(monkeypatch):
    a, b, _ = json.loads((FIXTURES / "here_routes_chicago_denver.json").read_text())["routes"]
    serve_two_routes = fake_urlopen({"routes": [a, b]}, calls=[])
    answers = iter([serve_two_routes, HTTPError("https://router.hereapi.com/v8/routes", 429, "Too Many", {}, None)])

    def urlopen(url, timeout=None):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer(url, timeout)

    monkeypatch.setattr(here, "urlopen", urlopen)

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert [route.duration_s for route in found] == [53177, 61515]


def test_the_toll_free_request_does_not_add_the_same_route_twice(monkeypatch):
    a, b, _ = json.loads((FIXTURES / "here_routes_chicago_denver.json").read_text())["routes"]
    monkeypatch.setattr(here, "urlopen", fake_urlopen({"routes": [a]}, {"routes": [b, b]}, calls=[]))

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert [route.duration_s for route in found] == [53177, 61515]


def test_the_toll_free_request_never_brings_the_total_above_three_routes(monkeypatch):
    # Seen live (Portland, ME to Presque Isle, ME): 2 routes, then 2 new toll-free ones made 4; the task asks for 3.
    a, b, c = json.loads((FIXTURES / "here_routes_chicago_denver.json").read_text())["routes"]
    points = flexpolyline.decode(c["sections"][0]["polyline"])
    d = {**c, "sections": [{**c["sections"][0], "polyline": flexpolyline.encode(points + points[-1:])}]}  # a 4th, distinct
    monkeypatch.setattr(here, "urlopen", fake_urlopen({"routes": [a, b]}, {"routes": [c, d]}, calls=[]))

    found = here.routes(CHICAGO, DENVER, MONDAY_8AM_CHICAGO, load_lb=45_000)

    assert [route.duration_s for route in found] == [53177, 61515, 66945]
