import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

from routing.providers import here, weather

FIXTURES = Path(__file__).parent / "fixtures"
HERE_CHICAGO_DENVER = ("here_geocode_chicago.json", "here_geocode_denver.json", "here_routes_chicago_denver.json")


def fake_urlopen(*fixture_names, calls):
    """Serves the responses in order (fixture file names or dicts) and records each GET URL or POST form."""
    bodies = iter(fixture_names)

    def urlopen(request, timeout=None):
        if isinstance(request, str):
            calls.append(request)
        else:
            calls.append(request.data.decode() if request.data else request.full_url)
        body = next(bodies)
        return io.BytesIO(json.dumps(body).encode() if isinstance(body, dict) else (FIXTURES / body).read_bytes())

    return urlopen


class FailingBody(io.BytesIO):
    """A response whose body fails while it is read (connection reset, truncated body)."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    def read(self, *args):
        raise self.error


def fake_open_meteo(weather, calls):
    """Answers like Open-Meteo from weather(lat, lon, utc_hour) -> (wind mph, rain in/h, snow in/h); records forms."""

    def urlopen(request, timeout=None):
        form = parse_qs(request.data.decode())
        calls.append(form)
        start, end = (datetime.fromisoformat(form[key][0]).replace(minute=0) for key in ("start_hour", "end_hour"))
        hours = [start + timedelta(hours=h) for h in range(int((end - start) / timedelta(hours=1)) + 1)]
        answers = []
        for lat, lon in zip(form["latitude"][0].split(","), form["longitude"][0].split(",")):
            values = [weather(float(lat), float(lon), hour.replace(tzinfo=timezone.utc)) for hour in hours]
            answers.append({"hourly": {
                "time": [hour.strftime("%Y-%m-%dT%H:%M") for hour in hours],
                "wind_speed_10m": [wind for wind, _, _ in values],
                "rain": [rain for _, rain, _ in values],
                "showers": [0.0] * len(hours),
                "snowfall": [snow for _, _, snow in values],
            }})
        return io.BytesIO(json.dumps(answers if len(answers) > 1 else answers[0]).encode())

    return urlopen


def calm(lat, lon, hour):
    return 0.0, 0.0, 0.0


def serve_chicago_denver(monkeypatch, here_calls=None):
    """HERE answers with the recorded Chicago -> Denver trip; the weather is calm unless a test replaces it."""
    here_calls = [] if here_calls is None else here_calls
    monkeypatch.setattr(here, "urlopen", fake_urlopen(*HERE_CHICAGO_DENVER, calls=here_calls))
    monkeypatch.setattr(weather, "urlopen", fake_open_meteo(calm, calls=[]))
