import http.client
import json
import os
from typing import NamedTuple
from urllib.parse import urlencode
from urllib.request import urlopen

import flexpolyline

from ..checkpoints import haversine_mi
from . import ProviderError

GEOCODE_URL = "https://geocode.search.hereapi.com/v1/geocode"
ROUTES_URL = "https://router.hereapi.com/v8/routes"
TIMEOUT_S = 15
TARE_LB = 33_000  # tractor and empty 53 ft trailer
MAX_GROSS_LB = 80_000  # federal limit
KG_PER_LB = 0.45359237


class Route(NamedTuple):
    duration_s: int
    points: list  # (lat, lon) along the road
    cum_seconds: list  # elapsed seconds at each point
    polyline: str  # HERE flexible polyline, decoded by the map in the browser


class Place(NamedTuple):
    lat: float
    lon: float
    label: str
    tz: str


def _get(url, params):
    query = urlencode({**params, "apiKey": os.environ.get("HERE_API_KEY", "")})
    try:
        with urlopen(f"{url}?{query}", timeout=TIMEOUT_S) as response:
            return json.load(response)
    # OSError: URLError, HTTPError, timeouts, resets; ValueError: a body that is not JSON. No message carries the URL.
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise ProviderError("HERE is not answering right now, try again in a minute") from error


def geocode(query):
    items = _get(GEOCODE_URL, {"q": query, "show": "tz", "limit": 1})["items"]
    if not items:
        raise ProviderError(f"No place found for '{query}'")
    item = items[0]
    return Place(item["position"]["lat"], item["position"]["lng"], item["address"]["label"], item["timeZone"]["name"])


def routes(origin, destination, departure, load_lb):
    params = {
        "transportMode": "truck",
        "origin": "{},{}".format(*origin),
        "destination": "{},{}".format(*destination),
        "alternatives": 2,
        "return": "polyline,summary",
        "spans": "names,length,duration",  # length,duration alone collapses into a single span
        "departureTime": departure.isoformat(),
        "vehicle[grossWeight]": round(min(load_lb + TARE_LB, MAX_GROSS_LB) * KG_PER_LB),
    }
    # shortcut: no via points, so HERE returns one section per route; join sections if vias are ever added.
    sections = [route["sections"][0] for route in _get(ROUTES_URL, params)["routes"]]
    if not sections:
        raise ProviderError("No truck route found between these places")
    if len(sections) < 3:
        seen = {section["polyline"] for section in sections}
        try:
            extra = _get(ROUTES_URL, {**params, "avoid[features]": "tollRoad"})["routes"]
        except ProviderError:
            extra = []  # the extra request is a bonus: keep the routes already found
        for route in extra:
            if route["sections"][0]["polyline"] not in seen:
                seen.add(route["sections"][0]["polyline"])
                sections.append(route["sections"][0])
    return [_route(section) for section in sections[:3]]  # the task asks for 3 options


def _route(section):
    """Points and elapsed seconds, spreading each span's duration over its points by distance."""
    points = flexpolyline.decode(section["polyline"])
    spans = section["spans"]
    ends = [span["offset"] for span in spans[1:]] + [len(points) - 1]
    cum_seconds = [0.0] * len(points)
    elapsed = 0.0
    for span, end in zip(spans, ends):
        start = span["offset"]
        legs = [haversine_mi(points[i - 1], points[i]) for i in range(start + 1, end + 1)]
        span_mi, done_mi = sum(legs), 0.0
        for i, leg in zip(range(start + 1, end + 1), legs):
            done_mi += leg
            cum_seconds[i] = elapsed + span["duration"] * (done_mi / span_mi if span_mi else 1)
        elapsed += span["duration"]
    return Route(section["summary"]["duration"], points, cum_seconds, section["polyline"])
