"""Place search for the origin/destination boxes.

Photon (OpenStreetMap data, built for search-as-you-type) is the primary source.
Nominatim is the fallback; its usage policy forbids autocomplete-style traffic,
so it only runs when Photon is down.
"""
from __future__ import annotations

import logging

import requests

from .cache import TTLCache

log = logging.getLogger(__name__)

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# North America: the risk rules use mph and pounds, so the app is built for US/Canada trucking.
NA_BBOX = "-168,15,-50,72"

_cache = TTLCache(ttl_s=3600)


class GeocodeError(RuntimeError):
    pass


def _label(parts: list[str | None]) -> str:
    out: list[str] = []
    for p in parts:
        if p and (not out or out[-1] != p):
            out.append(p)
    return ", ".join(out)


def _from_photon(data: dict) -> list[dict]:
    results = []
    for feat in data.get("features", []):
        props, coords = feat.get("properties", {}), feat.get("geometry", {}).get("coordinates")
        if not coords or len(coords) < 2:
            continue
        street = " ".join(x for x in (props.get("housenumber"), props.get("street")) if x)
        label = _label(
            [
                props.get("name") or street,
                props.get("city") or props.get("county"),
                props.get("state"),
                props.get("countrycode"),
            ]
        )
        if label:
            results.append({"label": label, "lat": float(coords[1]), "lon": float(coords[0])})
    return results


def _from_nominatim(data: list) -> list[dict]:
    return [
        {"label": item["display_name"], "lat": float(item["lat"]), "lon": float(item["lon"])}
        for item in data
        if "lat" in item and "lon" in item
    ]


def search_places(query: str, user_agent: str, limit: int = 6) -> list[dict]:
    q = " ".join(query.split())
    if len(q) < 2:
        return []
    key = q.lower()
    cached = _cache.get(key)
    if cached is not None:
        return cached

    headers = {"User-Agent": user_agent, "Accept-Language": "en"}
    results: list[dict] = []
    try:
        r = requests.get(
            PHOTON_URL,
            params={"q": q, "limit": limit, "lang": "en", "bbox": NA_BBOX},
            headers=headers,
            timeout=8,
        )
        r.raise_for_status()
        results = _from_photon(r.json())
    except (requests.RequestException, ValueError) as exc:
        log.warning("Photon failed (%s), falling back to Nominatim", exc)
        try:
            r = requests.get(
                NOMINATIM_URL,
                params={"q": q, "format": "jsonv2", "limit": limit, "countrycodes": "us,ca,mx"},
                headers=headers,
                timeout=8,
            )
            r.raise_for_status()
            results = _from_nominatim(r.json())
        except (requests.RequestException, ValueError) as exc2:
            raise GeocodeError("Place search is unavailable right now.") from exc2

    _cache.set(key, results)
    return results
