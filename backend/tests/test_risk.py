import pytest

from routing.risk import Level, classify


@pytest.mark.parametrize(
    ("wind_mph", "expected"),
    [
        (24.9, Level.LOW),
        (25, Level.MODERATE),
        (34.9, Level.MODERATE),
        (35, Level.HIGH),
        (45, Level.SEVERE),
        (55, Level.NO_TRAVEL),
    ],
)
def test_wind_uses_inclusive_lower_threshold(wind_mph, expected):
    assert classify(wind_mph=wind_mph, rain_in=0, snow_in=0, load_lb=0) == expected


@pytest.mark.parametrize(
    ("rain_in", "expected"),
    [
        (0.09, Level.LOW),
        (0.10, Level.MODERATE),
        (0.25, Level.HIGH),
        (0.50, Level.SEVERE),
        (1.00, Level.SEVERE),
        (1.01, Level.NO_TRAVEL),
    ],
)
def test_rain_thresholds_with_strict_no_travel(rain_in, expected):
    assert classify(wind_mph=0, rain_in=rain_in, snow_in=0, load_lb=0) == expected


@pytest.mark.parametrize(
    ("snow_in", "expected"),
    [
        (0.4, Level.LOW),
        (0.5, Level.MODERATE),
        (1.0, Level.HIGH),
        (2.0, Level.SEVERE),
        (3.0, Level.SEVERE),
        (3.1, Level.NO_TRAVEL),
    ],
)
def test_snow_thresholds_with_strict_no_travel(snow_in, expected):
    assert classify(wind_mph=0, rain_in=0, snow_in=snow_in, load_lb=0) == expected


@pytest.mark.parametrize(
    ("load_lb", "expected"),
    [
        (30_000, Level.SEVERE),
        (30_001, Level.NO_TRAVEL),
    ],
)
def test_wind_45_with_load_over_30000_lb_is_no_travel(load_lb, expected):
    assert classify(wind_mph=45, rain_in=0, snow_in=0, load_lb=load_lb) == expected


@pytest.mark.parametrize(
    ("wind_mph", "load_lb", "expected"),
    [
        (35, 40_000, Level.HIGH),
        (35, 40_001, Level.SEVERE),
        (44.5, 40_000, Level.HIGH),
        (44.5, 40_001, Level.SEVERE),
    ],
)
def test_wind_35_to_45_with_load_over_40000_lb_is_severe(wind_mph, load_lb, expected):
    assert classify(wind_mph=wind_mph, rain_in=0, snow_in=0, load_lb=load_lb) == expected


def test_load_rule_never_lowers_a_higher_level():
    assert classify(wind_mph=35, rain_in=1.01, snow_in=0, load_lb=45_000) == Level.NO_TRAVEL
