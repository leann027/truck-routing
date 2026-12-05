from enum import IntEnum


class Level(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


# Lower bound (inclusive) of Moderate, High, Severe, No Travel.
WIND_MPH = (25, 35, 45, 55)
RAIN_IN = (0.10, 0.25, 0.50, 1.00)  # No Travel is strictly above 1.00
SNOW_IN = (0.5, 1.0, 2.0, 3.0)  # No Travel is strictly above 3.0


def _level(value, thresholds, strict_top=False):
    *lower, top = thresholds
    above_top = value > top if strict_top else value >= top
    return Level(sum(value >= t for t in lower) + above_top)


def classify(wind_mph, rain_in, snow_in, load_lb):
    level = max(
        _level(wind_mph, WIND_MPH),
        _level(rain_in, RAIN_IN, strict_top=True),
        _level(snow_in, SNOW_IN, strict_top=True),
    )
    if wind_mph >= 45 and load_lb > 30_000:
        level = Level.NO_TRAVEL
    elif wind_mph >= 35 and load_lb > 40_000:
        level = max(level, Level.SEVERE)
    return level
