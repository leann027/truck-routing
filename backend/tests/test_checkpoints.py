from datetime import datetime, timezone

import pytest

from routing.checkpoints import build_checkpoints, corridor_grid, nearest_hour

MILES_PER_DEGREE_LAT = 69.0941  # 1° of latitude on a 3958.8 mi Earth radius
DEPARTURE = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)


def meridian_route(miles, hours):
    """Straight route north along longitude 0, driven at constant speed."""
    points = [(0.0, 0.0), (miles / MILES_PER_DEGREE_LAT, 0.0)]
    return points, [0, hours * 3600]


def test_checkpoints_every_interval_and_always_at_destination():
    points, cum_seconds = meridian_route(miles=110, hours=2)

    checkpoints = build_checkpoints(points, cum_seconds, interval_mi=25, departure=DEPARTURE)

    assert [c.mile for c in checkpoints] == pytest.approx([0, 25, 50, 75, 100, 110], abs=0.01)


@pytest.mark.parametrize(
    ("miles", "interval_mi", "expected_count"),
    [
        (110, 10, 12),  # 0, 10, ..., 100, 110
        (110, 50, 4),  # 0, 50, 100, 110
        (100, 25, 5),  # exact multiple: 0, 25, 50, 75, 100 (no duplicate at the end)
    ],
)
def test_checkpoint_count_for_each_interval(miles, interval_mi, expected_count):
    points, cum_seconds = meridian_route(miles=miles, hours=2)

    checkpoints = build_checkpoints(points, cum_seconds, interval_mi=interval_mi, departure=DEPARTURE)

    assert len(checkpoints) == expected_count


def test_checkpoint_position_is_interpolated_along_the_route():
    # Three-point route north along longitude 0: bends at mile 60, ends at mile 110.
    points = [(0.0, 0.0), (60 / MILES_PER_DEGREE_LAT, 0.0), (110 / MILES_PER_DEGREE_LAT, 0.0)]

    checkpoints = build_checkpoints(points, [0, 3600, 7200], interval_mi=25, departure=DEPARTURE)

    by_mile = {round(c.mile): c for c in checkpoints}
    assert by_mile[25].lat == pytest.approx(25 / MILES_PER_DEGREE_LAT, abs=1e-4)  # inside first segment
    assert by_mile[75].lat == pytest.approx(75 / MILES_PER_DEGREE_LAT, abs=1e-4)  # inside second segment
    assert by_mile[110].lat == pytest.approx(110 / MILES_PER_DEGREE_LAT, abs=1e-4)  # destination
    assert all(c.lon == pytest.approx(0) for c in checkpoints)


def test_eta_is_departure_plus_time_interpolated_at_the_checkpoint_mile():
    # Segment 1: 60 mi in 1 h (60 mph). Segment 2: 50 mi in 2 h (25 mph).
    points = [(0.0, 0.0), (60 / MILES_PER_DEGREE_LAT, 0.0), (110 / MILES_PER_DEGREE_LAT, 0.0)]

    checkpoints = build_checkpoints(points, [0, 3600, 3 * 3600], interval_mi=25, departure=DEPARTURE)

    etas = {round(c.mile): c.eta for c in checkpoints}
    expected = {
        0: datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc),
        25: datetime(2026, 12, 10, 8, 25, tzinfo=timezone.utc),  # 25 mi at 60 mph
        75: datetime(2026, 12, 10, 9, 36, tzinfo=timezone.utc),  # 1 h + 15 mi at 25 mph (36 min)
        110: datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc),  # 3 h total
    }
    for mile, eta in expected.items():
        assert abs((etas[mile] - eta).total_seconds()) < 1


def test_midpoint_miles_covered_sum_to_route_length_and_destination_is_not_zero():
    points, cum_seconds = meridian_route(miles=110, hours=2)

    checkpoints = build_checkpoints(points, cum_seconds, interval_mi=25, departure=DEPARTURE)

    # Checkpoints at 0, 25, 50, 75, 100, 110: each covers half the gap to each neighbour.
    assert [c.miles_covered for c in checkpoints] == pytest.approx([12.5, 25, 25, 25, 17.5, 5], abs=0.01)
    assert sum(c.miles_covered for c in checkpoints) == pytest.approx(110, abs=0.01)


@pytest.mark.parametrize(
    ("eta", "expected"),
    [
        (datetime(2026, 12, 10, 10, 29, 59, tzinfo=timezone.utc), datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)),
        (datetime(2026, 12, 10, 10, 30, tzinfo=timezone.utc), datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)),
        (datetime(2026, 12, 10, 23, 45, tzinfo=timezone.utc), datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)),
    ],
)
def test_eta_is_rounded_to_the_nearest_forecast_hour(eta, expected):
    assert nearest_hour(eta) == expected


@pytest.mark.parametrize("cell, inside", [
    ((40.0, -100.0), True),   # the point itself
    ((41.0, -100.0), True),   # 1° north: 69.1 mi
    ((41.5, -100.0), False),  # 1.5° north: 103.6 mi
    ((40.0, -101.5), True),   # 1.5° west at 40°N: about 79 mi (69.1 x cos 40° = 52.9 mi per degree)
    ((40.0, -102.0), False),  # 2° west: about 106 mi
    ((41.0, -101.5), False),  # diagonal: about 105 mi (69.1 mi north, 79 mi west)
])
def test_corridor_grid_keeps_half_degree_cells_within_the_band_of_a_point(cell, inside):
    assert (cell in corridor_grid([(40.0, -100.0)], spacing_deg=0.5, band_mi=100)) is inside


def test_corridor_grid_merges_the_cells_of_nearby_points_once():
    cells = corridor_grid([(40.0, -100.0), (40.0, -101.0)], spacing_deg=0.5, band_mi=100)

    assert (40.0, -102.5) in cells  # about 79 mi from the second point, 132 mi from the first
    assert (40.0, -98.5) in cells  # about 79 mi from the first point, 132 mi from the second
