# Safest Route: weather-aware truck routing

A React + Django web app that helps a truck driver choose the safest of three routes, based on the weather at the hour the truck will reach each point, the load weight and the travel time.

**Live app:** https://servidor.tailea52df.ts.net/truck-routing/

## What it does

1. The driver enters origin, destination, departure (local time at the origin), load weight and how often to check the weather (every 10, 25 or 50 miles).
2. The backend asks HERE for up to 3 truck routes, places a checkpoint every N miles on each one, and computes the truck's ETA at each checkpoint.
3. It fetches the hourly Open-Meteo forecast for every checkpoint in one request and reads the hour closest to each ETA.
4. Each checkpoint gets a risk level (Low, Moderate, High, Severe, No Travel) from the wind, rain and snow thresholds plus the load rules.
5. The routes are ranked by No Travel, Severe and High miles, then average risk, then travel time; the winner is shown as a road sign with the reason in one line ("Avoids 160 mi of high-risk weather on Route A, for 45 min more").
6. The map shows all routes, the checkpoints colored by risk (all of the selected route's, and the other routes' risky ones; tap one for its ETA and weather), and a weather heatmap of an even grid within 100 mi of the routes with a 0–48 hour slider. Moving the slider never calls the network: each heatmap cell already carries its risk for every hour.

If every route crosses No Travel weather, the app suggests leaving later. If HERE finds fewer than 3 routes, it says so.

## Stack

| Layer | Choice |
|---|---|
| Frontend | React 19, TypeScript, Vite, MapLibre GL JS with OpenFreeMap tiles |
| Backend | Django (plain `JsonResponse` views, no ORM), Python 3.12 with uv |
| Routing and geocoding | HERE Routing v8 (`truck` mode, gross weight) and Geocoding & Search v7 |
| Weather | Open-Meteo hourly forecast (no key) |
| Hosting | One Docker image (Django serves the React build with WhiteNoise), deployed on every push to `main` |

The reasoning behind each choice, the exact reading of the risk rules, the recommendation order and the known limitations are in [`docs/assessment.md`](docs/assessment.md).

## Project layout

```
backend/
  routing/risk.py          risk level of one checkpoint (thresholds + load rules)
  routing/checkpoints.py   checkpoint miles, positions, ETAs and miles covered
  routing/recommend.py     route summaries and the best-route choice
  routing/plan.py          builds a trip plan from the providers and the rules above
  routing/providers/       HERE and Open-Meteo clients
  routing/views.py         POST /api/plan, input validation
  tests/                   pytest; providers are faked from recorded responses
frontend/
  src/trip.ts              pure helpers over the API response (tested with Vitest)
  src/MapView.tsx          MapLibre map: routes, checkpoints, heatmap
  src/App.tsx              form, recommendation sign, route list, hour slider
```

The domain logic (`risk.py`, `checkpoints.py`, `recommend.py`) is pure Python with no Django and no network.

## Run it locally

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 22+, and a HERE API key.

```bash
cp .env.example .env                  # then set HERE_API_KEY and DJANGO_SECRET_KEY
cd backend && uv sync && uv run python manage.py runserver   # API on :8000
cd frontend && npm install && npm run dev                    # app on :5173, proxies /api to :8000
```

## Tests

```bash
cd backend && uv run pytest -q    # 116 tests: rules, checkpoints, recommendation, providers, API
cd frontend && npm test           # Vitest: formatting, recommendation reason, origin clock
```

Backend tests never reach the network: `tests/conftest.py` refuses any provider call a test did not fake.

## API

`POST /api/plan`

```json
{ "origin": "Chicago, IL", "destination": "Denver, CO", "departure": "2026-12-07T08:00", "load_lb": 35000, "interval_mi": 25 }
```

Returns `routes` (HERE polyline, duration, average risk, miles by level, checkpoints with ETA, weather and level), `recommended` (index), `postpone` (bool) and `heatmap` (GeoJSON grid points with `h0`…`h48` risk levels, plus the grid's `spacing_deg`). Invalid input answers 400 and a provider failure 502, both with an `error` message for the user.
