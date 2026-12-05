import http.client
import json
import logging
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..checkpoints import nearest_hour
from . import ProviderError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_S = 15
logger = logging.getLogger(__name__)


def forecast(cells, start, end):
    """{cell: {UTC hour: (wind mph, rain + showers in/h, snowfall in/h)}} for each (lat, lon) cell."""
    form = {
        "latitude": ",".join(str(lat) for lat, _ in cells),
        "longitude": ",".join(str(lon) for _, lon in cells),
        "hourly": "wind_speed_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "start_hour": _utc_hour(start),
        "end_hour": _utc_hour(nearest_hour(end)),  # the last ETA reads its nearest hour, maybe the next one
    }
    try:
        with urlopen(Request(FORECAST_URL, data=urlencode(form).encode()), timeout=TIMEOUT_S) as response:
            answers = json.load(response)
    # OSError: URLError, HTTPError, timeouts, resets; ValueError: a body that is not JSON.
    except (OSError, ValueError, http.client.HTTPException) as error:
        if isinstance(error, HTTPError):  # Open-Meteo has no key, so its answer is safe to log
            try:
                reason = error.read(200)
            except (OSError, http.client.HTTPException):
                reason = b"(body unreadable)"
            logger.warning("Open-Meteo answered %s: %s", error.code, reason)
        raise ProviderError("The weather service is not answering right now, try again in a minute") from error
    if isinstance(answers, dict):  # a single point comes back as an object, not a list
        answers = [answers]
    # Open-Meteo snaps each point to its grid, so answers are matched to cells by order, not coordinates.
    return {cell: _hours(answer["hourly"]) for cell, answer in zip(cells, answers)}


def _hours(hourly):
    return {
        datetime.fromisoformat(time).replace(tzinfo=timezone.utc): (wind, rain + showers, snow)
        for time, wind, rain, showers, snow in zip(
            hourly["time"], hourly["wind_speed_10m"], hourly["rain"], hourly["showers"], hourly["snowfall"]
        )
    }


def _utc_hour(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M")
