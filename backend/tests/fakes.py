import io
import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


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
