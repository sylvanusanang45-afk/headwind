"""Orchestrates a trip analysis: routes -> checkpoints -> weather -> risk -> recommendation.

The expensive part (routing and forecasts) happens once. After that we hold the
full hourly forecast for every checkpoint in memory, so re-scoring a route for a
different departure time (the departure advisor) or a different forecast hour
(the heatmap) is just indexing into arrays, with no further API calls.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .geo import METERS_PER_MILE, cumulative_distances, point_at, slice_path, snap
from .recommend import build_rationale, rank_key
from .risk import RISK_KEYS, Assessment, Risk, assess
from .routing_provider import OSRMClient, RawRoute, get_route_options, via_summary
from .timeline import DriveClock, clock_offset
from .weather import PointForecast, Sample, fetch_forecasts

MAX_CHECKPOINTS = 400  # per route; protects the free weather API on very long trips
HEAT_HOURS = 48
ADVISOR_STEP_H = 3
TRUCK_SPEED_FACTOR = 1.10  # OSRM models cars; loaded trucks are governed and slow on grades


@dataclass
class Checkpoint:
    index: int
    dist_m: float
    lat: float
    lon: float
    key: tuple[float, float]  # snapped forecast grid point
    drive_s: float  # driving seconds from the origin
    seg_lo_m: float  # stretch of road this checkpoint stands for
    seg_hi_m: float


@dataclass
class RouteModel:
    id: str
    label: str
    via: str
    coords: list[tuple[float, float]]
    cum: list[float]
    distance_m: float
    clock: DriveClock
    checkpoints: list[Checkpoint]

    @property
    def drive_s(self) -> float:
        return self.clock.total_s

    def elapsed_s(self, hos: bool) -> float:
        return clock_offset(self.drive_s) if hos else self.drive_s


@dataclass
class Evaluated:
    cp: Checkpoint
    eta_ts: float
    forecast: PointForecast
    sample: Sample
    assessment: Assessment


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def pick_interval_mi(distance_mi: float, setting: str | int) -> float:
    """10/25/50 mile spacing. 'auto' scales it to the trip so short trips get detail."""
    if str(setting) in ("10", "25", "50"):
        return float(setting)
    if distance_mi <= 150:
        return 10.0
    if distance_mi <= 600:
        return 25.0
    return 50.0


def checkpoint_distances(total_m: float, interval_m: float) -> list[float]:
    ds = [0.0]
    d = interval_m
    while d < total_m - 0.25 * interval_m:  # don't drop a checkpoint right next to the destination
        ds.append(d)
        d += interval_m
    ds.append(total_m)
    return ds


def build_route_model(rid: str, label: str, raw: RawRoute, interval_m: float, truck_factor: float) -> RouteModel:
    cum = cumulative_distances(raw.coords)
    scale = raw.distance_m / cum[-1] if cum[-1] > 0 else 1.0
    cum = [c * scale for c in cum]  # make vertex distances agree with the router's own total
    clock = DriveClock(
        raw.step_dist_m,
        [s * truck_factor for s in raw.step_dur_s],
        raw.distance_m,
        raw.duration_s * truck_factor,
    )
    ds = checkpoint_distances(raw.distance_m, interval_m)
    cps: list[Checkpoint] = []
    for i, d in enumerate(ds):
        lat, lon = point_at(raw.coords, cum, d)
        lo = 0.0 if i == 0 else (ds[i - 1] + d) / 2
        hi = raw.distance_m if i == len(ds) - 1 else (d + ds[i + 1]) / 2
        cps.append(Checkpoint(i, d, lat, lon, (snap(lat), snap(lon)), clock.seconds_at(d), lo, hi))
    return RouteModel(rid, label, via_summary(raw), raw.coords, cum, raw.distance_m, clock, cps)


def evaluate(
    model: RouteModel,
    forecasts: dict[tuple[float, float], PointForecast],
    departure_ts: float,
    load_lbs: float,
    hos: bool,
) -> list[Evaluated]:
    out = []
    for cp in model.checkpoints:
        elapsed = clock_offset(cp.drive_s) if hos else cp.drive_s
        eta = departure_ts + elapsed
        fc = forecasts[cp.key]
        s = fc.at(eta)
        out.append(Evaluated(cp, eta, fc, s, assess(s.wind_mph, s.rain_in_hr, s.snow_in_hr, load_lbs)))
    return out


def summarize(evals: list[Evaluated], model: RouteModel) -> dict:
    miles = [0.0] * len(RISK_KEYS)
    weighted = 0.0
    for e in evals:
        seg_mi = (e.cp.seg_hi_m - e.cp.seg_lo_m) / METERS_PER_MILE
        lvl = int(e.assessment.level)
        miles[lvl] += seg_mi
        weighted += lvl * seg_mi
    total_mi = model.distance_m / METERS_PER_MILE
    worst = max(range(len(evals)), key=lambda i: (int(evals[i].assessment.level), evals[i].sample.wind_mph))
    return {
        "miles_by_level": {k: round(m, 2) for k, m in zip(RISK_KEYS, miles)},
        "avg_risk": round(weighted / total_mi, 3) if total_mi else 0.0,
        "max_level": int(max(e.assessment.level for e in evals)),
        "worst_index": worst,
    }


def _checkpoint_payload(e: Evaluated) -> dict:
    s, cp = e.sample, e.cp
    return {
        "i": cp.index,
        "mile": round(cp.dist_m / METERS_PER_MILE, 1),
        "lat": round(cp.lat, 4),
        "lon": round(cp.lon, 4),
        "eta": iso(e.eta_ts),
        "utc_offset_s": e.forecast.utc_offset_s,
        "tz": e.forecast.tz,
        "level": int(e.assessment.level),
        "wind": round(s.wind_mph, 1),
        "gust": round(s.gust_mph, 1),
        "rain": round(s.rain_in_hr, 3),
        "snow": round(s.snow_in_hr, 3),
        "temp": round(s.temp_f),
        "condition": s.condition,
        "reasons": list(e.assessment.reasons),
        "beyond_forecast": s.beyond_forecast,
    }


def _route_payload(model: RouteModel, evals: list[Evaluated], summary: dict, departure_ts: float, hos: bool) -> dict:
    min_spacing = max(30.0, model.distance_m / 2500)
    segments = [
        {
            "level": int(e.assessment.level),
            "path": slice_path(model.coords, model.cum, e.cp.seg_lo_m, e.cp.seg_hi_m, min_spacing),
        }
        for e in evals
    ]
    elapsed = model.elapsed_s(hos)
    last = evals[-1]
    return {
        "id": model.id,
        "label": model.label,
        "via": model.via,
        "distance_mi": round(model.distance_m / METERS_PER_MILE, 1),
        "drive_s": round(model.drive_s),
        "rest_s": round(elapsed - model.drive_s),
        "depart": iso(departure_ts),
        "eta": iso(departure_ts + elapsed),
        "eta_utc_offset_s": last.forecast.utc_offset_s,
        "eta_tz": last.forecast.tz,
        "summary": summary,
        "segments": segments,
        "checkpoints": [_checkpoint_payload(e) for e in evals],
    }


def build_heat(models: list[RouteModel], forecasts: dict, base_ts: float, load_lbs: float) -> dict:
    """Risk level for every corridor point for each hour 0..48, packed as a digit string per point."""
    points: dict[tuple[float, float], tuple[float, float]] = {}
    for m in models:
        for cp in m.checkpoints:
            points.setdefault(cp.key, (cp.lat, cp.lon))
    out = []
    for key, (lat, lon) in points.items():
        fc = forecasts[key]
        digits = []
        for h in range(HEAT_HOURS + 1):
            s = fc.at(base_ts + h * 3600)
            digits.append(str(int(assess(s.wind_mph, s.rain_in_hr, s.snow_in_hr, load_lbs).level)))
        out.append({"lat": round(lat, 4), "lon": round(lon, 4), "s": "".join(digits)})
    return {"base": iso(base_ts), "hours": HEAT_HOURS + 1, "points": out}


def build_advisor(models: list[RouteModel], forecasts: dict, departure_ts: float, load_lbs: float, hos: bool) -> dict:
    """Score the best route for departures every 3 h over the next 48 h (no extra API calls)."""
    options = []
    for off in range(0, HEAT_HOURS + 1, ADVISOR_STEP_H):
        dep = departure_ts + off * 3600
        best = None
        for m in models:
            summary = summarize(evaluate(m, forecasts, dep, load_lbs, hos), m)
            key = rank_key(summary, m.elapsed_s(hos))
            if best is None or key < best[0]:
                best = (key, m, summary)
        key, m, summary = best
        options.append(
            {
                "offset_h": off,
                "departure": iso(dep),
                "route_id": m.id,
                "miles_by_level": summary["miles_by_level"],
                "avg_risk": summary["avg_risk"],
                "key": list(key),
            }
        )
    first = options[0]
    best_opt = min(options, key=lambda o: (tuple(o["key"]), o["offset_h"]))
    message = "Your chosen departure is already the lowest-risk option in the next 48 hours."
    if tuple(best_opt["key"]) < tuple(first["key"]):
        a, b = first["key"], best_opt["key"]
        idx = next(i for i in range(len(a)) if a[i] != b[i])
        wait = best_opt["offset_h"]
        when = f"Leaving {wait} h later" if wait else "Leaving as planned"
        if idx <= 2:
            noun = ("No Travel", "Severe", "High")[idx]
            message = f"{when} cuts {noun} miles on the best route from {a[idx]} to {b[idx]}."
        elif idx == 3:
            message = f"{when} lowers the average risk from {a[idx]:.2f} to {b[idx]:.2f}."
    return {
        "step_h": ADVISOR_STEP_H,
        "options": options,
        "best_offset_h": best_opt["offset_h"] if tuple(best_opt["key"]) < tuple(first["key"]) else 0,
        "message": message,
    }


def analyze(
    origin: dict,
    destination: dict,
    departure_ts: float,
    load_lbs: float,
    interval_setting: str | int,
    hos: bool,
    osrm: OSRMClient,
    truck_factor: float = TRUCK_SPEED_FACTOR,
) -> dict:
    raws, warnings = get_route_options(
        osrm, (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"]), want=3
    )
    if raws[0].distance_m < 200:
        raise ValueError("Origin and destination are too close together to route.")

    interval_mi = pick_interval_mi(raws[0].distance_m / METERS_PER_MILE, interval_setting)
    longest_mi = max(r.distance_m for r in raws) / METERS_PER_MILE
    interval_mi = max(interval_mi, longest_mi / MAX_CHECKPOINTS)
    interval_m = interval_mi * METERS_PER_MILE

    models = [
        build_route_model(f"r{i + 1}", f"Route {chr(65 + i)}", raw, interval_m, truck_factor)
        for i, raw in enumerate(raws)
    ]

    needed = list(dict.fromkeys(cp.key for m in models for cp in m.checkpoints))
    forecasts = fetch_forecasts(needed)

    evaluated = {m.id: evaluate(m, forecasts, departure_ts, load_lbs, hos) for m in models}
    summaries = {m.id: summarize(evaluated[m.id], m) for m in models}

    payloads = []
    for m in models:
        p = _route_payload(m, evaluated[m.id], summaries[m.id], departure_ts, hos)
        p["rank_key"] = rank_key(summaries[m.id], m.elapsed_s(hos))
        payloads.append(p)

    fastest = min(payloads, key=lambda p: p["drive_s"])
    shortest = min(payloads, key=lambda p: p["distance_mi"])
    for p in payloads:
        p["tags"] = [t for t, r in (("fastest", fastest), ("shortest", shortest)) if r is p]
        p["delay_vs_fastest_s"] = p["drive_s"] - fastest["drive_s"]

    ranked = sorted(payloads, key=lambda p: (p["rank_key"], p["distance_mi"]))
    for i, p in enumerate(ranked):
        p["rank"] = i + 1
    rationale = build_rationale(ranked)
    best = ranked[0]

    if best["summary"]["miles_by_level"]["no_travel"] > 0:
        warnings.append(
            "Every route has No Travel conditions at this departure time. "
            "Check the departure advisor for a safer window."
        )
    beyond = sum(1 for cp in best["checkpoints"] if cp["beyond_forecast"])
    if beyond:
        warnings.append(
            f"{beyond} checkpoint ETAs fall past the end of the forecast, so the last available hour was used."
        )

    base_ts = round(departure_ts / 3600) * 3600
    for p in payloads:
        p.pop("rank_key")
    return {
        "request": {
            "origin": origin,
            "destination": destination,
            "departure": iso(departure_ts),
            "load_lbs": load_lbs,
            "hos": hos,
        },
        "recommended_id": best["id"],
        "rationale": rationale,
        "routes": payloads,
        "heat": build_heat(models, forecasts, base_ts, load_lbs),
        "advisor": build_advisor(models, forecasts, departure_ts, load_lbs, hos),
        "warnings": warnings,
        "meta": {
            "interval_mi": round(interval_mi, 1),
            "interval_mode": "auto" if str(interval_setting) == "auto" else "manual",
            "truck_speed_factor": truck_factor,
            "weather_source": " + ".join(sorted({fc.source for fc in forecasts.values()})),
            "generated_at": iso(datetime.now(timezone.utc).timestamp()),
        },
    }