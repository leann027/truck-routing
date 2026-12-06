"""Builds a trip plan: places, routes, checkpoints. Calls the providers; the rules live in the pure modules."""

from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from routing.checkpoints import build_checkpoints, corridor_grid, nearest_hour
from routing.providers import here, weather
from routing.recommend import recommend, summarize
from routing.risk import Level, classify

SLIDER_HOURS = 48  # the heatmap slider shows 0..48 h after departure
SLIDER = timedelta(hours=SLIDER_HOURS)
MAX_DAYS_AHEAD = 14
# Open-Meteo's free API counts each point as one call and allows 600 a minute: stay below it in one request.
MAX_CELLS = 300  # two trips a minute fit, even back to back
CHECKPOINT_CELLS = 180  # the rest of the budget goes to the heatmap's grid
BAND_MI = 100  # the heatmap covers this far on each side of every route
GRID_SPACINGS_DEG = (0.5, 0.75, 1.0, 1.5, 2.0)  # the finest that fits the budget


class InvalidTrip(ValueError):
    """The request cannot describe a trip; the message tells the user what to fix."""


def plan(origin, destination, departure, load_lb, interval_mi, now):
    start, end = here.geocode(origin), here.geocode(destination)
    if start[:2] == end[:2]:  # different words, one place ("Chicago" and "Chicago, IL")
        raise InvalidTrip("Origin and destination are the same place")
    departure = departure.replace(tzinfo=ZoneInfo(start.tz))  # the driver enters local time at the origin
    # Checked here because only the origin's time zone makes "now" comparable; the driver types whole minutes.
    if not now.replace(second=0, microsecond=0) <= departure <= now + timedelta(days=MAX_DAYS_AHEAD):
        raise InvalidTrip(f"Departure must be between now and {MAX_DAYS_AHEAD} days ahead, local time at the origin")
    found = here.routes(start[:2], end[:2], departure, load_lb)
    # From here on, UTC: adding hours to a zoned time moves the wall clock, which is off by 1 h across DST.
    departure = departure.astimezone(timezone.utc)
    checkpoints = [build_checkpoints(route.points, route.cum_seconds, interval_mi, departure) for route in found]
    step = 0.1
    while len(route_cells := {_cell(c, step) for route in checkpoints for c in route}) > CHECKPOINT_CELLS:
        step *= 2  # long trips at short intervals: nearby checkpoints share a coarser forecast cell
    # The heatmap gets its own even grid around the routes: the corridor's weather, not just the road's.
    points = [(c.lat, c.lon) for route in checkpoints for c in route]
    for spacing in GRID_SPACINGS_DEG:
        if len(route_cells | (grid := corridor_grid(points, spacing, BAND_MI))) <= MAX_CELLS:
            break
    cells = sorted(route_cells | grid)
    last_eta = max(route[-1].eta for route in checkpoints)
    hourly = weather.forecast(cells, departure, max(last_eta, departure + SLIDER))
    routes, summaries = [], []
    for route, route_checkpoints in zip(found, checkpoints):
        points = [_checkpoint(c, hourly, load_lb, step) for c in route_checkpoints]
        summary = summarize([(p["level"], p["miles_covered"]) for p in points], route.duration_s)
        summaries.append(summary)
        routes.append({
            "polyline": route.polyline,
            "duration_s": route.duration_s,
            "avg_risk": summary.avg_risk,
            "miles_by_level": {level.name.lower(): miles for level, miles in summary.miles_by_level.items()},
            "checkpoints": points,
        })
    best = recommend(summaries)
    # The recommended route is the safest one: No Travel miles there mean every route has them.
    postpone = summaries[best].miles_by_level[Level.NO_TRAVEL] > 0
    heatmap = _heatmap(sorted(grid), spacing, hourly, departure, load_lb)
    return {"routes": routes, "recommended": best, "postpone": postpone, "heatmap": heatmap}


def _heatmap(cells, spacing, hourly, departure, load_lb):
    """GeoJSON points with flat h0..h48 risk levels, so the map's slider only swaps which property it reads."""
    hours = [nearest_hour(departure + timedelta(hours=h)) for h in range(SLIDER_HOURS + 1)]
    return {
        "type": "FeatureCollection",
        "spacing_deg": spacing,
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {f"h{h}": classify(*hourly[(lat, lon)][hour], load_lb) for h, hour in enumerate(hours)},
            }
            for lat, lon in cells
        ],
    }


def _checkpoint(checkpoint, hourly, load_lb, step):
    """A checkpoint as JSON, classified with the forecast for the hour nearest its ETA (not the departure)."""
    eta = checkpoint.eta.astimezone(timezone.utc)
    wind, rain, snow = hourly[_cell(checkpoint, step)][nearest_hour(eta)]
    return {
        "mile": checkpoint.mile,
        "lat": checkpoint.lat,
        "lon": checkpoint.lon,
        "eta": eta.isoformat(timespec="seconds"),
        "miles_covered": checkpoint.miles_covered,
        "wind_mph": wind,
        "rain_in": rain,
        "snow_in": snow,
        "level": classify(wind, rain, snow, load_lb),
    }


def _cell(checkpoint, step):
    """Weather is fetched per grid cell (0.1 degree, about 7 mi, unless the trip needs too many): nearby checkpoints
    share one forecast."""
    return round(round(checkpoint.lat / step) * step, 2), round(round(checkpoint.lon / step) * step, 2)
