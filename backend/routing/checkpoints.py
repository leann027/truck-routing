import bisect
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

EARTH_RADIUS_MI = 3958.8
# A destination closer than this to the last interval checkpoint replaces it (same weather cell, no new info).
MIN_LAST_GAP_MI = 0.5


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    miles_covered: float  # midpoint interval: half the gap to each neighbour


def haversine_mi(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def _cumulative_miles(points):
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_mi(a, b))
    return cum


def _at_mile(mile, points, cum, cum_seconds):
    """Position and elapsed seconds, linearly interpolated inside the route segment containing `mile`."""
    i = max(bisect.bisect_right(cum, mile) - 1, 0)
    i = min(i, len(points) - 2)
    seg = cum[i + 1] - cum[i]
    f = (mile - cum[i]) / seg if seg else 0.0
    (lat1, lon1), (lat2, lon2) = points[i], points[i + 1]
    seconds = cum_seconds[i] + f * (cum_seconds[i + 1] - cum_seconds[i])
    return lat1 + f * (lat2 - lat1), lon1 + f * (lon2 - lon1), seconds


def build_checkpoints(points, cum_seconds, interval_mi, departure):
    cum = _cumulative_miles(points)
    total = cum[-1]
    count = math.ceil((total - MIN_LAST_GAP_MI) / interval_mi)
    miles = [i * interval_mi for i in range(count)] + [total]
    last = len(miles) - 1
    checkpoints = []
    for i, mile in enumerate(miles):
        lat, lon, seconds = _at_mile(mile, points, cum, cum_seconds)
        covered = (miles[min(i + 1, last)] - miles[max(i - 1, 0)]) / 2
        checkpoints.append(Checkpoint(mile, lat, lon, departure + timedelta(seconds=seconds), covered))
    return checkpoints


def corridor_grid(points, spacing_deg, band_mi):
    """Grid cells (multiples of spacing_deg) within band_mi of any point: the heatmap's even corridor."""
    dlat = band_mi / (2 * math.pi * EARTH_RADIUS_MI / 360)
    cells = set()
    for lat, lon in points:
        # Degrees of longitude shrink toward the poles: size the search box at its most poleward edge.
        dlon = dlat / math.cos(math.radians(min(89.0, abs(lat) + dlat)))
        for i in range(math.ceil((lat - dlat) / spacing_deg), math.floor((lat + dlat) / spacing_deg) + 1):
            for j in range(math.ceil((lon - dlon) / spacing_deg), math.floor((lon + dlon) / spacing_deg) + 1):
                cell = (round(i * spacing_deg, 6), round(j * spacing_deg, 6))
                if haversine_mi((lat, lon), cell) <= band_mi:
                    cells.add(cell)
    return cells


def nearest_hour(eta):
    """Forecast data is hourly: use the hour closest to the ETA (half past rounds up)."""
    return (eta + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
