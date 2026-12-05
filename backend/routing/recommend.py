from dataclasses import dataclass

from routing.risk import Level


@dataclass
class RouteSummary:
    miles_by_level: dict
    avg_risk: float  # mile-weighted mean of Level values (0 Low .. 4 No Travel)
    duration_s: float


def summarize(segments, duration_s):
    """`segments`: (Level, miles covered) per checkpoint."""
    miles_by_level = {level: 0 for level in Level}
    for level, miles in segments:
        miles_by_level[level] += miles
    total = sum(miles_by_level.values())
    avg_risk = sum(level * miles for level, miles in miles_by_level.items()) / total if total else 0.0
    return RouteSummary(miles_by_level, avg_risk, duration_s)


def _key(summary):
    miles = summary.miles_by_level
    # Miles rounded to 1 mi and average risk to 1 decimal so near-ties fall through to travel time
    # ("balancing" risk and time).
    return (
        miles[Level.NO_TRAVEL] > 0,  # any No Travel is worse than none, before rounding
        round(miles[Level.NO_TRAVEL]),
        round(miles[Level.SEVERE]),
        round(miles[Level.HIGH]),
        round(summary.avg_risk, 1),
        summary.duration_s,
    )


def recommend(summaries):
    """Index of the best route: lexicographic order of `_key`, lower is better."""
    return min(range(len(summaries)), key=lambda i: _key(summaries[i]))
