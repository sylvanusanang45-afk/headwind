"""Route options from OSRM, with a fallback that guarantees three distinct routes.

OSRM's `alternatives` feature often returns only one or two routes on long
trips. When that happens we ask for routes through a waypoint pushed out to the
left or right of the main route, keep the ones that are genuinely different and
not absurdly long, and stop at three.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import requests

from .geo import (
    bearing_deg,
    cumulative_distances,
    offset_point,
    overlap_fraction,
    point_at,
)

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://router.project-osrm.org"
DUPLICATE_OVERLAP = 0.96  # a route sharing >=96% of its path with a kept route is a duplicate
MAX_DISTANCE_RATIO = 1.6  # reject via-point detours more than 60% longer than the fastest route
MAX_DURATION_RATIO = 1.8


class RoutingError(RuntimeError):
    pass


class NoRouteError(RoutingError):
    pass


@dataclass
class RawRoute:
    coords: list[tuple[float, float]]  # (lat, lon)
    distance_m: float
    duration_s: float
    step_dist_m: list[float] = field(default_factory=list)
    step_dur_s: list[float] = field(default_factory=list)
    road_m: dict[str, float] = field(default_factory=dict)  # road label -> metres driven on it


def _road_label(step: dict) -> str | None:
    ref = (step.get("ref") or "").split(";")[0].strip()
    name = (step.get("name") or "").strip()
    return ref or name or None


def _parse_route(route: dict) -> RawRoute:
    coords = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    raw = RawRoute(coords=coords, distance_m=route["distance"], duration_s=route["duration"])
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            raw.step_dist_m.append(step["distance"])
            raw.step_dur_s.append(step["duration"])
            label = _road_label(step)
            if label:
                raw.road_m[label] = raw.road_m.get(label, 0.0) + step["distance"]
    return raw


class OSRMClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL, user_agent: str = "headwind"):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent

    def route(self, waypoints: list[tuple[float, float]], alternatives: bool) -> list[RawRoute]:
        coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
        params = {
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
            "alternatives": "3" if alternatives else "false",
        }
        url = f"{self.base_url}/route/v1/driving/{coord_str}"
        last: Exception | None = None
        for _ in range(2):
            try:
                resp = self.session.get(url, params=params, timeout=40)
                if resp.status_code == 400:
                    body = resp.json() if resp.content else {}
                    if body.get("code") in ("NoRoute", "NoSegment"):
                        raise NoRouteError("No drivable route was found between those two places.")
                resp.raise_for_status()
                body = resp.json()
                if body.get("code") == "NoRoute":
                    raise NoRouteError("No drivable route was found between those two places.")
                if body.get("code") != "Ok":
                    raise RoutingError(body.get("message") or f"Router error: {body.get('code')}")
                return [_parse_route(r) for r in body["routes"]]
            except NoRouteError:
                raise
            except (requests.RequestException, ValueError, KeyError, RoutingError) as exc:
                last = exc
                log.warning("OSRM request failed: %s", exc)
        raise RoutingError(f"The routing service is not responding ({last}). Try again shortly.")


def _is_new(candidate: RawRoute, kept: list[RawRoute]) -> bool:
    return all(overlap_fraction(candidate.coords, k.coords) < DUPLICATE_OVERLAP for k in kept)


def _via_candidates(base: RawRoute, scale: float) -> list[tuple[float, float]]:
    cum = cumulative_distances(base.coords)
    total = cum[-1]
    mid = point_at(base.coords, cum, total * 0.5)
    a = point_at(base.coords, cum, total * 0.45)
    b = point_at(base.coords, cum, total * 0.55)
    heading = bearing_deg(a[0], a[1], b[0], b[1])
    # Push the waypoint sideways by 15% of the trip length (1.5 km to 150 km), times `scale`.
    dist = min(max(total * 0.15, 1500.0), 150_000.0) * scale
    return [offset_point(mid[0], mid[1], (heading + side) % 360, dist) for side in (90, 270)]


def get_route_options(
    client: OSRMClient, origin: tuple[float, float], dest: tuple[float, float], want: int = 3
) -> tuple[list[RawRoute], list[str]]:
    """Return up to `want` distinct routes (fastest first) and any warnings."""
    warnings: list[str] = []
    found = sorted(client.route([origin, dest], alternatives=True), key=lambda r: r.duration_s)
    kept: list[RawRoute] = []
    for r in found:
        if _is_new(r, kept):
            kept.append(r)
    kept = kept[:want]

    if len(kept) < want:
        fastest = kept[0]
        for scale in (1.0, 1.8):
            for via in _via_candidates(fastest, scale):
                if len(kept) >= want:
                    break
                try:
                    options = client.route([origin, via, dest], alternatives=False)
                except NoRouteError:
                    continue
                except RoutingError as exc:
                    log.warning("via-point route failed: %s", exc)
                    continue
                cand = options[0]
                if cand.distance_m > fastest.distance_m * MAX_DISTANCE_RATIO:
                    continue
                if cand.duration_s > fastest.duration_s * MAX_DURATION_RATIO:
                    continue
                if _is_new(cand, kept):
                    kept.append(cand)
            if len(kept) >= want:
                break

    kept.sort(key=lambda r: r.duration_s)
    if len(kept) < want:
        warnings.append(
            f"Only {len(kept)} distinct route{'s' if len(kept) != 1 else ''} could be found for this trip."
        )
    return kept, warnings


def via_summary(route: RawRoute, top: int = 3) -> str:
    """Name the roads that carry most of the distance, e.g. "I 80, I 76"."""
    roads = sorted(route.road_m.items(), key=lambda kv: kv[1], reverse=True)[:top]
    names = [name for name, metres in roads if metres >= 0.03 * route.distance_m]
    return ", ".join(names) or "Local roads"
