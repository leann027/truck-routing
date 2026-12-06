# Assessment: Full Stack Developer — Weather-Aware Truck Routing

## Task

Build a React + Django web app that helps a truck driver choose the safest route based on weather, load weight and travel time.

## Requirements

- The user enters origin and destination, departure date/time and load weight.
- Generate 3 route options using a routing API.
- Sample weather every 10 / 25 / 50 miles, using the truck's estimated arrival time at each checkpoint.
- Classify weather risk with the given thresholds and load rules.
- Recommend the best route, balancing weather risk and travel time.
- Show all routes, checkpoints, risk levels, ETAs and route summaries on a map.
- Show a weather heatmap along the trip corridor with a 0–48 hour forecast slider.
- Deliverables: GitHub repository, hosted application, 5–10 minute walkthrough video.

Evaluation: 40 % routes, weather, risk and recommendation logic · 40 % UI, map and heatmap smoothness and performance · 15 % code quality · 5 % documentation and walkthrough. Correctness and clarity come before extra features.

## Out of scope

- A routing engine: third-party APIs provide routing, geocoding and weather.
- User accounts, saved trips or any database.
- Turn-by-turn navigation, live traffic re-routing, tolls and fuel.

## It fails even if it works when

- The forecast slider stutters or fetches data on each move.
- A checkpoint uses the weather at departure time instead of the weather at its ETA.
- The recommendation ignores the load rules, or picks a route with No Travel stretches while a safer one exists.
- Fewer than 3 routes are shown without saying why.
- The hosted link is down or asleep when reviewers open it.
- The routing API key reaches the browser or the repository.

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React + MapLibre] -->|POST /api/plan| D[Django]
    D -->|geocoding| HG[HERE Geocoding & Search]
    D -->|truck routes, alternatives=2| HR[HERE Routing v8]
    D -->|hourly wind, rain, showers, snowfall| OM[Open-Meteo]
    D -->|routes, checkpoints, summaries,<br/>recommendation, corridor heatmap| U
```

```mermaid
sequenceDiagram
    participant B as Browser
    participant D as Django /api/plan
    participant H as HERE Routing
    participant W as Open-Meteo
    B->>D: origin, destination, departure, load (lb), interval (mi)
    D->>H: geocode origin and destination
    D->>H: truck route, departure time, gross weight (kg)
    H-->>D: up to 3 routes (flexible polyline, durations)
    D->>D: checkpoints every N mi + destination, ETA at each
    D->>D: weather cells for the checkpoints + an even grid within 100 mi of the routes (≤ 300 points)
    D->>W: one hourly forecast request, departure .. max(last ETA, departure + 48 h)
    W-->>D: wind (mph), rain + showers, snowfall (in/h)
    D->>D: risk per checkpoint, route summaries, recommendation, heatmap grid h0..h48
    D-->>B: one JSON response
    B->>B: slider changes the heatmap hour locally (no network)
```

The domain logic is plain Python with no Django and no network, so every rule is unit-tested:

| Module | Responsibility |
|---|---|
| `backend/routing/risk.py` | Risk level of one checkpoint from wind, rain, snow and load |
| `backend/routing/checkpoints.py` | Checkpoint miles, position, ETA, miles covered, forecast hour, heatmap grid around the routes |
| `backend/routing/recommend.py` | Route summary and best-route choice |

## Design decisions

### Routing and geocoding: HERE Routing v8 and Geocoding & Search API v7

HERE has a real `truck` transport mode that takes the vehicle weight, and `alternatives=2` returns up to 3 routes for long trips. The OpenRouteService free tier limits alternative routes to 100 km, too short for trucking. If HERE returns fewer than 3 routes, one fallback request (`avoid[features]=tollRoad`) is tried, duplicates are dropped and at most 3 routes are kept; if there is still no third route, the app shows the ones it has and says so.

### Weather: Open-Meteo

No API key, many coordinates per request, `mph` and `inch` units, hourly data up to 16 days ahead. Rain is `rain + showers` (`rain` alone excludes convective showers); `precipitation` is not used because it includes snow. Wind is sustained `wind_speed_10m`, since the task says "Wind" with no mention of gusts. Checkpoints are deduplicated into 0.1° cells, and the heatmap grid is added to the same request (see Known limitations for the per-minute budget).

### Backend: plain Django

One API endpoint (`POST /api/plan`, plus `/health` for the container) and no persistence, so plain views returning `JsonResponse`: no Django REST Framework, no ORM, no admin. The HERE key stays on the server; the browser only calls `/api/*`.

### Frontend: React, Vite, TypeScript and MapLibre GL JS

- The heatmap is a MapLibre `heatmap` layer. Each corridor cell carries flat properties `h0` … `h48` (risk level 0–4); the slider calls `setPaintProperty('heatmap-weight', ['get', 'h<hour>'])`, so moving it never re-sends data or calls the network.
- Low risk has weight 0, so calm weather does not paint the map.
- Checkpoints are a WebGL `circle` layer, not DOM markers: hundreds of HTML markers would drop the frame rate.
- Base map: OpenFreeMap `positron`, which needs no key. It is nearly colorless on purpose: only the recommended route (road-sign green) and the weather carry color.
- The recommendation is shown as a road sign with its reason in one line, computed against the fastest route (miles of High or worse avoided, extra time).
- The heatmap is its own even grid, not the checkpoints: points every 0.5° (coarser on long trips: 0.75°, 1°, 1.5°, 2°) within 100 mi of any route, so weather beside the road shows too. The response carries the grid's `spacing_deg`; each point's blur radius is about 2.4 grid steps and doubles per zoom level, so neighbouring points blend into one surface at any zoom and an area at one level reads as that level's color.
- Weather beside the road is shown, not scored: route risk and the recommendation use only the checkpoints, the weather the truck will actually drive through.
- The selected route shows all its checkpoints; the other routes show only their checkpoints at Moderate or worse, so every route's risk is visible at a glance.
- The default departure is the next whole hour on New York's clock: the earliest US clock, so it is never in the past at a US origin, and the first plan shows the weather coming now rather than tomorrow's.

### Hosting: one container on a home server

Django serves the built React app with WhiteNoise: one URL and no CORS. The container runs on a home server and is published through Tailscale Funnel; a push to `main` builds the image on GitHub Actions and deploys it.

Render was tried first and dropped: Open-Meteo rate-limits its free API by IP, and the shared outbound IPs of two Render regions (Oregon and Ohio) had already used up the daily quota before this app's first request (`429 Daily API request limit exceeded`). A server with its own IP gets the whole quota.

## Risk rules: how the thresholds are read

| Condition | Moderate | High | Severe | No Travel |
|---|---|---|---|---|
| Wind (mph) | ≥ 25 | ≥ 35 | ≥ 45 | ≥ 55 |
| Rain (in/h) | ≥ 0.10 | ≥ 0.25 | ≥ 0.50 | > 1.00 |
| Snow (in/h) | ≥ 0.5 | ≥ 1.0 | ≥ 2.0 | > 3.0 |

- The task's ranges overlap at their edges (0.25 is both Moderate and High). Each level starts at its lower bound, inclusive, except No Travel for rain and snow, which the task defines as strictly above 1.00 and 3.0.
- Forecast values are decimals, so the gaps between ranges (34 and 35 mph) are closed: 34.9 mph is Moderate.
- A checkpoint takes the highest level of the three conditions.
- Load rules apply after the table, as floors that never lower a level:
  - wind ≥ 45 mph and load > 30,000 lb → No Travel;
  - wind ≥ 35 mph and load > 40,000 lb → at least Severe.
- "Load weight" is the cargo weight the user enters; the load rules use it directly.

## Checkpoints

- One checkpoint every N miles from the origin, plus the destination. A destination closer than 0.5 mi to the last interval checkpoint replaces it: it would fall in the same weather cell.
- Position and elapsed time are interpolated linearly inside the route segment that contains each checkpoint mile (constant speed within a segment).
- ETA = departure + elapsed time. The forecast is hourly, so the ETA is rounded to the nearest hour (half past rounds up).
- Each checkpoint covers half the distance to each neighbour. The miles covered add up to the route length, and the destination never counts as 0 miles.

## Route recommendation

Routes are compared on this key, lowest first:

1. any No Travel miles (yes before no);
2. No Travel miles, rounded to 1 mi;
3. Severe miles, rounded to 1 mi;
4. High miles, rounded to 1 mi;
5. average risk weighted by miles covered (Low 0 … No Travel 4), rounded to 1 decimal;
6. travel time.

Items 3–6 are the task's order. No Travel goes first because a route with any No Travel stretch should never be recommended while another one avoids it. Rounding makes near-ties fall through to travel time, which is how "balancing weather risk and travel time" is read: without it, a route 6 hours slower would win by 0.01 of average risk. If even the recommended route has No Travel miles, every route has them, and the app warns the driver to postpone.

## Inputs and time

- The departure time is local time at the origin, not the browser's time zone; ETAs and the slider hours are shown on that same clock (origin time).
- The heatmap slider is hours after departure (0–48).
- Valid input: departure from now to 14 days ahead, load from 0 to 80,000 lb, origin different from destination.
- HERE expects gross vehicle weight in kilograms: the app sends the load plus an assumed 33,000 lb tare (tractor and empty 53 ft trailer), capped at the 80,000 lb federal limit.

## Known limitations

- Rounding groups values into buckets: 0.849 and 0.851 average risk do not tie although they are closer than 0.80 and 0.83.
- Open-Meteo's free API is for non-commercial use, which fits this assessment.
- Open-Meteo's free API counts every point in a request as one call, about 600 a minute per IP. Each trip asks for at most 300 points (two trips a minute fit): at most 180 for the checkpoints and the rest for the heatmap grid. A trip needing more checkpoint cells (coast to coast at 10 mi: about 730 of 0.1°) uses coarser ones (0.2°, 0.4°, …), so nearby checkpoints share a forecast; checkpoints and ETAs stay every N mi. The heatmap grid also gets coarser on long trips (1.5° coast to coast), so small storms blur. More than two trips in the same minute can still be refused, and the app then asks to try again in a minute.
- The app is only up while the home server is on.
