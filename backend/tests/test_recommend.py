import pytest

from routing.recommend import RouteSummary, recommend, summarize
from routing.risk import Level


def test_summary_has_miles_per_level_and_mile_weighted_average_risk():
    segments = [
        (Level.LOW, 12.5),
        (Level.MODERATE, 25),
        (Level.HIGH, 25),
        (Level.SEVERE, 10),
        (Level.LOW, 27.5),
    ]

    summary = summarize(segments, duration_s=7200)

    assert summary.miles_by_level == {
        Level.LOW: 40,
        Level.MODERATE: 25,
        Level.HIGH: 25,
        Level.SEVERE: 10,
        Level.NO_TRAVEL: 0,
    }
    # (0*40 + 1*25 + 2*25 + 3*10) / 100 mi
    assert summary.avg_risk == pytest.approx(1.05)
    assert summary.duration_s == 7200


def make_summary(no_travel=0, severe=0, high=0, avg_risk=0.0, duration_h=1):
    miles = {level: 0 for level in Level}
    miles.update({Level.NO_TRAVEL: no_travel, Level.SEVERE: severe, Level.HIGH: high})
    return RouteSummary(miles, avg_risk, duration_h * 3600)


def test_fewest_severe_miles_wins_even_if_slower():
    fast_but_severe = make_summary(severe=20, duration_h=5)
    slow_and_safe = make_summary(severe=0, duration_h=10)

    assert recommend([fast_but_severe, slow_and_safe]) == 1


def test_tie_on_severe_then_fewest_high_miles_wins():
    more_high = make_summary(severe=10, high=30, duration_h=5)
    less_high = make_summary(severe=10, high=5, duration_h=10)

    assert recommend([more_high, less_high]) == 1


def test_tie_on_severe_and_high_then_lowest_average_risk_wins():
    riskier = make_summary(severe=10, high=5, avg_risk=1.4, duration_h=5)
    calmer = make_summary(severe=10, high=5, avg_risk=0.8, duration_h=10)

    assert recommend([riskier, calmer]) == 1


def test_tie_on_everything_else_then_shortest_duration_wins():
    slower = make_summary(severe=10, high=5, avg_risk=0.8, duration_h=10)
    faster = make_summary(severe=10, high=5, avg_risk=0.8, duration_h=6)

    assert recommend([slower, faster]) == 1


def test_route_without_no_travel_beats_one_with_no_travel_even_with_more_severe():
    has_no_travel = make_summary(no_travel=5, severe=0, duration_h=5)
    no_no_travel = make_summary(no_travel=0, severe=40, duration_h=10)

    assert recommend([has_no_travel, no_no_travel]) == 1


def test_average_risk_difference_below_one_decimal_is_a_tie_so_faster_wins():
    calmer_but_slow = make_summary(severe=10, high=5, avg_risk=0.80, duration_h=12)
    slightly_riskier_but_fast = make_summary(severe=10, high=5, avg_risk=0.83, duration_h=6)

    assert recommend([calmer_but_slow, slightly_riskier_but_fast]) == 1


def test_severe_miles_difference_below_one_mile_is_a_tie_so_faster_wins():
    clean_but_slow = make_summary(severe=0, duration_h=12)
    tiny_severe_but_fast = make_summary(severe=0.4, duration_h=6)

    assert recommend([clean_but_slow, tiny_severe_but_fast]) == 1


def test_any_no_travel_never_ties_with_a_clean_route_even_if_faster():
    tiny_no_travel_but_fast = make_summary(no_travel=0.4, duration_h=6)
    clean_but_slow = make_summary(no_travel=0, duration_h=12)

    assert recommend([tiny_no_travel_but_fast, clean_but_slow]) == 1
