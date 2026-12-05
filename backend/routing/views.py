import json
from datetime import datetime, timezone

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from routing.plan import InvalidTrip, plan
from routing.providers import ProviderError

FIELDS = ("origin", "destination", "departure", "load_lb", "interval_mi")
INTERVALS_MI = (10, 25, 50)
MAX_LOAD_LB = 80_000
MAX_PLACE_CHARS = 200  # longer is not an address: it would go to HERE and come back in error messages


@csrf_exempt  # no cookies, session or login: there is nothing for a cross-site request to ride on
@require_POST
def plan_view(request):
    try:
        return JsonResponse(plan(**_trip(request.body), now=datetime.now(timezone.utc)))
    except InvalidTrip as error:
        return JsonResponse({"error": str(error)}, status=400)
    except ProviderError as error:  # its message is written for the user and never carries the key
        return JsonResponse({"error": str(error)}, status=502)


def _trip(raw):
    """Validates the request body at the trust boundary, before any provider is called."""
    try:
        body = json.loads(raw)
    except ValueError:
        raise InvalidTrip("The request must be JSON") from None
    if not isinstance(body, dict):
        raise InvalidTrip(f"Send a JSON object with: {', '.join(FIELDS)}")
    if missing := [field for field in FIELDS if field not in body]:
        raise InvalidTrip(f"Missing fields: {', '.join(missing)}")
    origin, destination = body["origin"], body["destination"]
    if not (isinstance(origin, str) and isinstance(destination, str) and origin.strip() and destination.strip()):
        raise InvalidTrip("Origin and destination must be place names")
    if max(len(origin), len(destination)) > MAX_PLACE_CHARS:
        raise InvalidTrip(f"Origin and destination must be at most {MAX_PLACE_CHARS} characters")
    if origin.strip().lower() == destination.strip().lower():
        raise InvalidTrip("Origin and destination must be different places")
    try:
        departure = datetime.fromisoformat(body["departure"])
    except (TypeError, ValueError):
        raise InvalidTrip("Departure must be a local date and time like 2026-12-07T08:00") from None
    load_lb = body["load_lb"]
    if isinstance(load_lb, bool) or not isinstance(load_lb, (int, float)) or not 0 <= load_lb <= MAX_LOAD_LB:
        raise InvalidTrip(f"Load must be a number of pounds from 0 to {MAX_LOAD_LB:,}")
    if body["interval_mi"] not in INTERVALS_MI:
        raise InvalidTrip("Checkpoint interval must be 10, 25 or 50 miles")
    return {
        "origin": origin.strip(),
        "destination": destination.strip(),
        "departure": departure,
        "load_lb": load_lb,
        "interval_mi": body["interval_mi"],
    }
