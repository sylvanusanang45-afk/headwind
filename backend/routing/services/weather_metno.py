"""Backup forecast source: MET Norway Locationforecast (free, no key, needs a User-Agent).

Used automatically when Open-Meteo refuses us, which happens on shared hosting IPs.
Differences from Open-Meteo that matter here:

* One request per location, so we fan out across a few threads.
* No precipitation type. We treat precipitation as snow when the symbol says snow or the
  air is at or below freezing, converting liquid to snowfall at a 10:1 ratio.
* No gust data in the compact feed, so gusts are reported equal to sustained wind.
* No time zone info. The offset is estimated from longitude (labelled "UTC-7" and so on).
* Hourly for ~2.5 days, then every 6 hours. Lookups use the nearest available time.
"""
from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from .weather import PointForecast, WeatherError

log = logging.getLogger(__name__)

API_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
MS_TO_MPH = 2.236936
MM_TO_IN = 1 / 25.4
SNOW_RATIO = 10.0
MAX_WORKERS = 6
ATTEMPTS = 2


def _condition_code(symbol: str, snowy: bool, mm_hr: float) -> int:
    base = symbol.rsplit("_", 1)[0] if symbol else ""
    if "thunder" in base:
        return 95
    if "snow" in base:
        return 75 if "heavy" in base else 71 if "light" in base else 73
    if "sleet" in base:
        return 69 if "heavy" in base else 68
    if "rain" in base:
        if "showers" in base:
            return 82 if "heavy" in base else 80 if "light" in base else 81
        return 65 if "heavy" in base else 61 if "light" in base else 63
    if snowy and mm_hr > 0:
        return 73
    return {"clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45}.get(base, 3)


def parse(data: dict, lon: float) -> PointForecast:
    times, wind, rain, snow, temp, code = [], [], [], [], [], []
    for entry in data["properties"]["timeseries"]:
        t = int(datetime.fromisoformat(entry["time"].replace("Z", "+00:00")).timestamp())
        block = entry["data"]
        details = block["instant"]["details"]
        celsius = float(details.get("air_temperature", 0.0))

        nxt, span = block.get("next_1_hours"), 1.0
        if nxt is None:
            nxt, span = block.get("next_6_hours"), 6.0
        mm_hr, symbol = 0.0, ""
        if nxt:
            mm_hr = float(nxt.get("details", {}).get("precipitation_amount", 0.0)) / span
            symbol = nxt.get("summary", {}).get("symbol_code", "")

        snowy = "snow" in symbol or celsius <= 0.0
        liquid_in = mm_hr * MM_TO_IN
        times.append(t)
        wind.append(float(details.get("wind_speed", 0.0)) * MS_TO_MPH)
        snow.append(liquid_in * SNOW_RATIO if snowy else 0.0)
        rain.append(0.0 if snowy else liquid_in)
        temp.append(celsius * 9 / 5 + 32)
        code.append(_condition_code(symbol, snowy, mm_hr))

    if not times:
        raise WeatherError("MET Norway returned an empty forecast")
    offset_h = round(lon / 15)
    return PointForecast(
        times=tuple(times),
        wind=tuple(wind),
        gust=tuple(wind),
        rain=tuple(rain),
        snow=tuple(snow),
        temp=tuple(temp),
        code=tuple(code),
        utc_offset_s=offset_h * 3600,
        tz=f"UTC{offset_h:+d}",
        source="MET Norway",
    )


def _fetch_one(session: requests.Session, point: tuple[float, float]) -> PointForecast:
    lat, lon = point
    last: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            resp = session.get(API_URL, params={"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}, timeout=20)
            resp.raise_for_status()
            return parse(resp.json(), lon)
        except (requests.RequestException, KeyError, ValueError, WeatherError) as exc:
            last = exc
            if attempt < ATTEMPTS - 1:
                time.sleep(1.0)
    raise WeatherError(f"Could not load the weather forecast from either provider ({last}). Try again in a moment.")


def fetch_many(points: list[tuple[float, float]]) -> dict[tuple[float, float], PointForecast]:
    ua = os.environ.get("HTTP_USER_AGENT", "headwind-truck-routing/1.0 (set HTTP_USER_AGENT)")
    with requests.Session() as session:
        session.headers["User-Agent"] = ua
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            return dict(zip(points, pool.map(lambda p: _fetch_one(session, p), points)))