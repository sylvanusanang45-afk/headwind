"""Small geodesy helpers. Pure Python, no third-party deps."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right

EARTH_RADIUS_M = 6_371_008.8
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def cumulative_distances(coords: list[LatLon]) -> list[float]:
    """Running distance (metres) at every vertex of a polyline; first value is 0."""
    cum = [0.0]
    for (la1, lo1), (la2, lo2) in zip(coords, coords[1:]):
        cum.append(cum[-1] + haversine_m(la1, lo1, la2, lo2))
    return cum


def point_at(coords: list[LatLon], cum: list[float], d: float) -> LatLon:
    """Interpolate the position `d` metres along the polyline."""
    if d <= 0:
        return coords[0]
    if d >= cum[-1]:
        return coords[-1]
    i = bisect_right(cum, d)  # cum[i-1] <= d < cum[i]
    seg = cum[i] - cum[i - 1]
    t = 0.0 if seg == 0 else (d - cum[i - 1]) / seg
    return (
        coords[i - 1][0] + (coords[i][0] - coords[i - 1][0]) * t,
        coords[i - 1][1] + (coords[i][1] - coords[i - 1][1]) * t,
    )


def slice_path(
    coords: list[LatLon], cum: list[float], d0: float, d1: float, min_spacing_m: float = 0.0
) -> list[list[float]]:
    """Sub-polyline between two distances, thinned so the payload stays small."""
    path = [point_at(coords, cum, d0)]
    last = d0
    for idx in range(bisect_right(cum, d0), bisect_left(cum, d1)):
        if cum[idx] - last >= min_spacing_m:
            path.append(coords[idx])
            last = cum[idx]
    path.append(point_at(coords, cum, d1))
    return [[round(la, 5), round(lo, 5)] for la, lo in path]


def snap(value: float, step: float = 0.05) -> float:
    """Snap a coordinate to a grid so nearby checkpoints share one forecast lookup."""
    return round(round(value / step) * step, 2)


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def offset_point(lat: float, lon: float, bearing: float, distance_m: float) -> LatLon:
    ang = distance_m / EARTH_RADIUS_M
    b = math.radians(bearing)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(ang) + math.cos(p1) * math.sin(ang) * math.cos(b))
    l2 = l1 + math.atan2(
        math.sin(b) * math.sin(ang) * math.cos(p1), math.cos(ang) - math.sin(p1) * math.sin(p2)
    )
    return math.degrees(p2), ((math.degrees(l2) + 540) % 360) - 180


class PolylineIndex:
    """Grid index over a polyline so we can ask "how much of route A lies on route B?" quickly."""

    CELL = 0.05  # degrees, roughly 4-5.5 km

    def __init__(self, coords: list[LatLon], sample_m: float = 1000.0):
        cum = cumulative_distances(coords)
        self._cells: dict[tuple[int, int], list[LatLon]] = {}
        d = 0.0
        while d <= cum[-1]:
            self._add(point_at(coords, cum, d))
            d += sample_m
        self._add(coords[-1])

    def _cell(self, p: LatLon) -> tuple[int, int]:
        return (math.floor(p[0] / self.CELL), math.floor(p[1] / self.CELL))

    def _add(self, p: LatLon) -> None:
        self._cells.setdefault(self._cell(p), []).append(p)

    def near(self, p: LatLon, tol_m: float) -> bool:
        ci, cj = self._cell(p)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for q in self._cells.get((ci + di, cj + dj), ()):
                    if haversine_m(p[0], p[1], q[0], q[1]) <= tol_m:
                        return True
        return False


def overlap_fraction(a: list[LatLon], b: list[LatLon], tol_m: float = 2500.0) -> float:
    """Share of polyline `a` (sampled every ~3 km) that runs within `tol_m` of polyline `b`."""
    idx = PolylineIndex(b)
    cum = cumulative_distances(a)
    total = cum[-1]
    if total == 0:
        return 1.0
    n = max(10, int(total / 3000))
    hits = sum(1 for k in range(n + 1) if idx.near(point_at(a, cum, total * k / n), tol_m))
    return hits / (n + 1)
