import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from fakes import FIXTURES, HERE_CHICAGO_DENVER, calm, fake_open_meteo, fake_urlopen, serve_chicago_denver
from routing import plan as planner
from routing.providers import here, weather

MONDAY_8AM = datetime(2026, 12, 7, 8, 0)  # local time at the origin, as the driver enters it
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)  # fixed, so the 14-day window never ages these tests


def test_plan_returns_each_route_with_a_checkpoint_every_interval_plus_the_destination(monkeypatch):
    serve_chicago_denver(monkeypatch)

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert len(result["routes"]) == 3
    # Route 1 is 1,004.7 mi: checkpoints at 0, 50, ..., 1,000 (21) plus the destination.
    assert len(result["routes"][0]["checkpoints"]) == 22


def test_each_route_carries_the_here_polyline_for_the_map(monkeypatch):
    serve_chicago_denver(monkeypatch)
    recorded = json.loads((FIXTURES / "here_routes_chicago_denver.json").read_text())["routes"]

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert [route["polyline"] for route in result["routes"]] == [r["sections"][0]["polyline"] for r in recorded]


def test_the_departure_is_local_time_at_the_origin(monkeypatch):
    calls = []
    serve_chicago_denver(monkeypatch, calls)

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert parse_qs(urlparse(calls[2]).query)["departureTime"] == ["2026-12-07T08:00:00-06:00"]
    assert result["routes"][0]["checkpoints"][0]["eta"] == "2026-12-07T14:00:00+00:00"


def test_one_weather_request_for_distinct_cells_over_the_trip_and_the_48_hour_slider(monkeypatch):
    serve_chicago_denver(monkeypatch)
    forms = []
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(calm, forms))

    planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert len(forms) == 1
    cells = list(zip(forms[0]["latitude"][0].split(","), forms[0]["longitude"][0].split(",")))
    assert len(cells) == len(set(cells))
    assert len(cells) <= planner.MAX_CELLS  # Open-Meteo counts every point as a call
    assert forms[0]["start_hour"] == ["2026-12-07T14:00"]
    # The longest route takes 18.6 h, so departure + 48 h sets the end.
    assert forms[0]["end_hour"] == ["2026-12-09T14:00"]


@pytest.mark.parametrize("storm_hour, level", [
    (datetime(2026, 12, 8, 5, tzinfo=timezone.utc), 4),  # route 1 arrives 21:46 MST = 04:46Z, read as 05:00Z
    (datetime(2026, 12, 7, 14, tzinfo=timezone.utc), 0),  # the same storm at departure time does not count
])
def test_each_checkpoint_reads_the_weather_at_its_own_eta(monkeypatch, storm_hour, level):
    serve_chicago_denver(monkeypatch)

    def storm_over_denver(lat, lon, hour):
        return (60.0, 0.0, 0.0) if (lat, lon, hour) == (39.7, -105.0, storm_hour) else (0.0, 0.0, 0.0)

    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(storm_over_denver, calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    destination = result["routes"][0]["checkpoints"][-1]
    assert destination["eta"] == "2026-12-08T04:46:17+00:00"
    assert destination["level"] == level


@pytest.mark.parametrize("load_lb, level", [
    (45_000, 3),  # wind >= 35 mph and load > 40,000 lb: at least Severe
    (20_000, 2),  # the table alone: 40 mph is High (gross weight 53,000 lb must not trigger the rule)
])
def test_the_load_rules_use_the_cargo_weight_the_driver_entered(monkeypatch, load_lb, level):
    serve_chicago_denver(monkeypatch)
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(lambda lat, lon, hour: (40.0, 0.0, 0.0), calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=load_lb, interval_mi=50, now=NOW)

    assert {c["level"] for route in result["routes"] for c in route["checkpoints"]} == {level}


def test_in_calm_weather_the_fastest_route_is_recommended_without_a_postpone_warning(monkeypatch):
    serve_chicago_denver(monkeypatch)

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert [route["duration_s"] for route in result["routes"]] == [53177, 61515, 66945]
    assert [route["avg_risk"] for route in result["routes"]] == [0.0, 0.0, 0.0]
    assert result["recommended"] == 0
    assert result["postpone"] is False


def test_with_no_travel_on_every_route_the_driver_is_told_to_postpone(monkeypatch):
    serve_chicago_denver(monkeypatch)
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(lambda lat, lon, hour: (60.0, 0.0, 0.0), calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    miles = result["routes"][result["recommended"]]["miles_by_level"]
    assert miles["no_travel"] == pytest.approx(1004.7, abs=2)  # the whole route: HERE says 1,616,942 m
    assert miles["low"] == miles["moderate"] == miles["high"] == miles["severe"] == 0
    assert result["postpone"] is True


NEBRASKA_55_MI_OFF_I80 = (41.5, -99.0)


@pytest.fixture
def roomy_budget(monkeypatch):
    """Room for the finest grid: these tests are about coverage; the budget test covers the coarser grids."""
    monkeypatch.setattr(planner, "MAX_CELLS", 10_000)  # I-80 runs at about 40.7°N there: 0.8° of latitude, 55 mi


def test_the_heatmap_covers_a_half_degree_grid_around_the_routes(monkeypatch, roomy_budget):
    serve_chicago_denver(monkeypatch)
    forms = []
    gale_at_5h = datetime(2026, 12, 7, 19, tzinfo=timezone.utc)  # departure 14:00Z + 5 h
    windy = lambda lat, lon, hour: (60.0, 0.0, 0.0) if hour == gale_at_5h else (0.0, 0.0, 0.0)  # noqa: E731
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(windy, forms))

    heatmap = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)["heatmap"]

    assert heatmap["type"] == "FeatureCollection"
    assert heatmap["spacing_deg"] == 0.5  # the map sizes each cell's blur with it
    cells = {tuple(f["geometry"]["coordinates"]) for f in heatmap["features"]}  # [lon, lat]
    assert all(lon % 0.5 == 0 and lat % 0.5 == 0 for lon, lat in cells)
    assert NEBRASKA_55_MI_OFF_I80[::-1] in cells  # off the road, within the 100 mi band
    assert (-99.0, 37.0) not in cells  # southern Kansas: 130 mi south of I-70, the nearest route
    requested = set(zip(*(map(float, forms[0][key][0].split(",")) for key in ("longitude", "latitude"))))
    assert cells <= requested
    for feature in heatmap["features"]:
        assert feature["properties"] == {f"h{hour}": 4 if hour == 5 else 0 for hour in range(49)}


def test_a_storm_off_the_roads_shows_on_the_heatmap_but_not_in_route_risk(monkeypatch, roomy_budget):
    serve_chicago_denver(monkeypatch)
    storm = lambda lat, lon, hour: (60.0, 0.0, 0.0) if (lat, lon) == NEBRASKA_55_MI_OFF_I80 else (0.0, 0.0, 0.0)  # noqa: E731
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(storm, calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert all(route["miles_by_level"]["low"] > 0 and route["avg_risk"] == 0 for route in result["routes"])
    assert result["recommended"] == 0  # all calm: the fastest
    stormy = [f for f in result["heatmap"]["features"] if tuple(f["geometry"]["coordinates"]) == NEBRASKA_55_MI_OFF_I80[::-1]]
    assert stormy[0]["properties"]["h0"] == 4


def test_times_are_elapsed_time_across_a_daylight_saving_change(monkeypatch):
    serve_chicago_denver(monkeypatch)
    spring_forward_eve = datetime(2027, 3, 14, 0, 0)  # Chicago skips 02:00-03:00 that night; 00:00 CST is 06:00Z

    result = planner.plan("Chicago", "Denver", spring_forward_eve, load_lb=45_000, interval_mi=50,
                          now=datetime(2027, 3, 10, tzinfo=timezone.utc))

    # 06:00Z + 53,177 s (14 h 46 min 17 s) of driving, whatever the clocks do on the way.
    assert result["routes"][0]["checkpoints"][-1]["eta"] == "2027-03-14T20:46:17+00:00"
    assert len(result["heatmap"]["features"][0]["properties"]) == 49


def test_an_origin_in_a_half_hour_time_zone_reads_whole_utc_forecast_hours(monkeypatch):
    origin = json.loads((FIXTURES / "here_geocode_chicago.json").read_text())
    origin["items"][0]["timeZone"]["name"] = "Asia/Kolkata"  # UTC+05:30
    monkeypatch.setattr(here, "urlopen", fake_urlopen(origin, *HERE_CHICAGO_DENVER[1:], calls=[]))
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(calm, calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert result["routes"][0]["checkpoints"][0]["eta"] == "2026-12-07T02:30:00+00:00"  # 08:00 IST
    assert len(result["heatmap"]["features"][0]["properties"]) == 49


def test_a_storm_on_the_fastest_route_recommends_the_next_safest_one(monkeypatch):
    serve_chicago_denver(monkeypatch)
    only_on_route_1 = (40.7, -99.2)  # I-80 in Nebraska: found once in the recorded routes, not on routes 2 and 3
    storm = lambda lat, lon, hour: (60.0, 0.0, 0.0) if (lat, lon) == only_on_route_1 else (0.0, 0.0, 0.0)  # noqa: E731
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(storm, calls=[]))

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)

    assert result["routes"][0]["miles_by_level"]["no_travel"] > 0
    assert result["recommended"] == 1  # no No Travel miles, and faster than route 3 (61,515 s vs 66,945 s)
    assert result["postpone"] is False


def test_each_heatmap_cell_reads_its_own_forecast_with_the_load_rules(monkeypatch, roomy_budget):
    serve_chicago_denver(monkeypatch)
    denver, at_5h = (39.5, -105.0), datetime(2026, 12, 7, 19, tzinfo=timezone.utc)  # the grid cell by Denver

    def windy(lat, lon, hour):
        return (40.0, 0.0, 0.0) if ((lat, lon), hour) == (denver, at_5h) else (0.0, 0.0, 0.0)

    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(windy, calls=[]))

    heatmap = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=50, now=NOW)["heatmap"]

    assert (denver[1], denver[0]) in {tuple(f["geometry"]["coordinates"]) for f in heatmap["features"]}
    for feature in heatmap["features"]:
        is_denver = tuple(feature["geometry"]["coordinates"]) == (denver[1], denver[0])
        # 40 mph is High by the table; with more than 40,000 lb of load it is at least Severe (3).
        assert feature["properties"]["h5"] == (3 if is_denver else 0)


def test_a_trip_with_too_many_weather_cells_shares_coarser_cells_in_one_request(monkeypatch):
    # Open-Meteo's free API counts every point as a call (600 a minute): a long trip at 10 mi would always be refused.
    serve_chicago_denver(monkeypatch)
    forms = []
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(calm, forms))
    monkeypatch.setattr(planner, "CHECKPOINT_CELLS", 60)  # Chicago-Denver at 10 mi needs about 320 cells of 0.1°
    monkeypatch.setattr(planner, "MAX_CELLS", 100)

    result = planner.plan("Chicago", "Denver", MONDAY_8AM, load_lb=45_000, interval_mi=10, now=NOW)

    assert len(forms) == 1
    assert len(forms[0]["latitude"][0].split(",")) <= 100
    # Every checkpoint is still there, every 10 mi, each with its weather: route 1 is 1,004.7 mi.
    assert len(result["routes"][0]["checkpoints"]) == 102
    assert all(c["wind_mph"] == 0.0 for route in result["routes"] for c in route["checkpoints"])
