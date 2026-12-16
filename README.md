# Headwind: weather-aware truck routing

A React + Django app that compares three driving routes for a truck and recommends the safest one, based on the forecast at the hour the truck will actually be at each point, the weight of the load, and travel time.

**Live app:** _add your hosted URL here_ &nbsp;|&nbsp; **Walkthrough:** _add your Loom link here_

## What it does

You enter an origin, a destination, a departure time and a load weight. Headwind then:

1. Finds three distinct routes (OSRM alternatives, topped up with via-point routes when the router returns fewer than three).
2. Places checkpoints every 10, 25 or 50 miles (or picks the spacing for you based on trip length).
3. Works out the truck's ETA at each checkpoint, then looks up the forecast **for that hour**, not for "now".
4. Scores every checkpoint with the brief's wind, rain and snow thresholds plus the load rules.
5. Ranks the routes: fewest Severe miles, then fewest High miles, then lowest average risk, then shortest time.
6. Draws everything on a map: routes coloured by risk, checkpoint dots with ETA and conditions, and a 0 to 48 hour heatmap slider.

Extras I added because they matter to a driver or dispatcher:

- **Departure advisor.** Scores the best route for departures every 3 hours over the next 48. Often the answer to a bad forecast is "leave at 6 am", not "take the long way". It costs no extra API calls, because the full hourly forecast is already in memory.
- **Truck marker on the slider.** Drag the slider and a marker moves along the selected route, so you can see whether you'll drive into the storm or out of it.
- **Optional rest stops.** Toggle FMCSA hours-of-service (30 min after 8 h, 10 h off after 11 h) into the ETAs, since on a long trip that changes which weather you meet.
- **Local-time ETAs.** Each checkpoint shows its ETA in the time zone it's actually in.
- A plain-English reason for the recommendation, warnings (no drivable route, ETA past the forecast, every route blocked), and keyboard-friendly search boxes.

## Run it locally

You need Python 3.10+ and Node 18+.

```bash
# terminal 1: API
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional; put your contact email in HTTP_USER_AGENT
python manage.py runserver

# terminal 2: web app
cd frontend
npm install
npm run dev                        # http://localhost:5173 (proxies /api to Django)
```

No API keys are needed. Routing, geocoding and weather all use free, keyless services.

Backend tests (no network needed, 65 tests):

```bash
cd backend
python -m unittest discover -s routing/tests -t .
```

## How the risk logic works

All of this lives in `backend/routing/services/`. The brief's rules are in `risk.py` and nowhere else; the checkpoint table, the heatmap and the departure advisor all call the same `assess()` function, so they can't disagree.

**Thresholds.** The brief's table shares edge values (0.25 in/hr is both the top of Moderate and the bottom of High). I followed the No Travel column's own wording: "> 1.00" is No Travel, so 1.00 exactly is still Severe. So for rain and snow, each band includes its upper edge. Wind is given in whole-mph bands, so 34.6 mph is Moderate and 35 mph is High. The unit tests pin down every boundary.

**Load rules** are applied to the wind risk, and can only raise it:

| Wind | Load | Result |
|---|---|---|
| 55 mph or more | any | No Travel |
| 45 to 54 mph | over 30,000 lb | No Travel |
| 35 to 44 mph | over 40,000 lb | Severe |

A checkpoint's overall risk is the worst of wind, rain and snow.

**Wind uses sustained speed**, not gusts. Gusts are shown in the table when they're much higher, but the classification follows the spec's "wind" column.

**Miles per risk level.** Each checkpoint stands for the stretch of road halfway to its neighbours on each side. Severe miles, High miles and average risk are summed over those stretches.

**Ranking.** Compares `(No Travel miles, Severe miles, High miles, average risk, duration)` in that order. Two judgment calls, both documented in `recommend.py`:

- No Travel miles are compared first. A route you can't legally or safely drive shouldn't win because it has fewer Severe miles.
- Values are rounded (whole miles, two decimals of risk, whole minutes) before comparing. With checkpoints 10 to 50 miles apart, smaller differences are sampling noise, and rounding keeps the ordering consistent.

## How the data flows

```
React (Vite, Leaflet)  ->  POST /api/analyze/  ->  Django + DRF
                                                    |-- OSRM      routes + step timings
                                                    |-- Open-Meteo hourly forecast (batched, cached)
                                                    '-- risk, ranking, heatmap, advisor
```

- **Routing:** OSRM. `alternatives=3` often returns fewer routes on long trips, so I add routes through waypoints pushed left and right of the main route, keep ones that are genuinely different (less than 96% overlap) and not absurdly long, and stop at three.
- **ETAs:** the router's per-step durations give driving time to each checkpoint, scaled by 1.10 because OSRM models cars and a loaded truck is slower (`TRUCK_SPEED_FACTOR`).
- **Weather:** Open-Meteo returns ~10 days of hourly data for up to 80 locations per request. I fetch the whole forecast once per unique checkpoint (coordinates snapped to a 0.05 degree grid so the three routes share lookups, with a 20 minute cache), then index into it for any arrival time.
- **Heatmap:** the server returns, per corridor point, a 49 character string of risk levels (hour 0 to 48). The slider then runs entirely in the browser with no requests, which is why it stays smooth. It's drawn on a canvas as soft blobs that blend rather than add, so a dense row of Low points can never look "hot".
- **Checkpoint spacing "Auto":** 10 mi for trips up to 150 mi, 25 mi up to 600 mi, 50 mi beyond. Capped at 400 checkpoints per route to protect the free weather API.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health/` | Liveness check |
| `GET /api/geocode/?q=denver` | Place search for the origin and destination boxes (Photon, Nominatim fallback) |
| `POST /api/analyze/` | Body: `origin {lat, lon, label}`, `destination`, `departure` (ISO 8601), `load_lbs`, `interval` (`auto`, `10`, `25`, `50`), `hos` (bool) |

The analyze response includes `routes[]` (summary, risk-coloured `segments`, `checkpoints`), `recommended_id`, `rationale`, `heat`, `advisor`, `warnings` and `meta`.

## Deploying

**API (Render):** `render.yaml` is a ready blueprint. After deploying, set `CORS_ALLOWED_ORIGINS` to your frontend URL and `HTTP_USER_AGENT` to something with your contact details.

**Web app (Vercel or Netlify):** root directory `frontend`, build command `npm run build`, output `dist`, and one environment variable: `VITE_API_URL=https://your-api.onrender.com`.

Render's free tier sleeps when idle, so the first request after a quiet period can take about 30 seconds. Open the app once before sharing the link.

## Trade-offs and what I'd do next

- **OSRM's public server is a car router** meant for light use. It's fine for a demo, but a real product would use a truck-aware router (HGV profile with height, weight and hazmat restrictions) or a self-hosted OSRM (`OSRM_BASE_URL`).
- **Forecast resolution.** Open-Meteo's grid is a few kilometres wide and ETAs are matched to the nearest hour. That's reasonable for a corridor, but not for convective cells a few miles across.
- **Heatmap points are the checkpoints.** Weather doesn't stop at the road edge, so a wider corridor sampled laterally would be more honest. The blob radius approximates that.
- **Ice isn't scored.** The brief only defines wind, rain and snow, so freezing rain shows up as a condition label but doesn't change the risk level.
- **Next:** persistent saved trips, re-checking the forecast while en route, alerts when a checkpoint's risk changes, and NWS alerts for US trips.

## Project layout

```
backend/
  truckweather/            Django project and settings
  routing/
    views.py serializers.py urls.py     thin HTTP layer
    services/
      risk.py              thresholds and load rules (the single source of truth)
      recommend.py         ranking and rationale
      analysis.py          orchestration: routes -> checkpoints -> weather -> risk
      routing_provider.py  OSRM client, alternative routes
      weather.py           Open-Meteo client, batching, cache
      geocoding.py         place search
      timeline.py          driving time -> clock time, rest rules
      geo.py               distance and polyline helpers
    tests/                 65 unit and end-to-end tests
frontend/src/
  App.jsx                  state and layout
  components/              form, route cards, map, heat slider, table, advisor
  lib/                     risk colours, formatting, canvas heat layer
```

## Walkthrough outline (5 to 10 min)

1. **0:00** The problem and the brief; show the app with Denver to Salt Lake City.
2. **1:00** Enter a trip, explain the load weight hint, run it. Show the three routes and the recommendation reason.
3. **3:00** Click a checkpoint: ETA in local time, conditions, why it got its risk level. Change load from 30,000 to 42,000 lb and re-run to show the load rules biting.
4. **5:00** Drag the heatmap slider; point out the truck marker and the trip window. Play it.
5. **6:30** Departure advisor: pick a later departure and re-run.
6. **7:30** Code tour: `risk.py` (one source of truth), `analysis.py` (fetch once, re-score many times), tests, and the trade-offs above.
