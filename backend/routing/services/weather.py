"""Hourly forecasts: Open-Meteo first (free, no key), MET Norway as an automatic backup.

One request returns hourly data for up to ~80 locations, which is
what lets us score every checkpoint, the heatmap and the departure advisor from
a single round of calls: we fetch the whole forecast once and then index into it
for whatever arrival time we need.
"""
from __future__ import annotations

import logging
import os
import time
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests

from .cache import TTLCache

log = logging.getLogger(__name__)

# Optional paid key (OPEN_METEO_API_KEY) moves us to Open-Meteo's dedicated endpoint, which has no
# shared-IP rate limits. The free endpoint works fine without it.
_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip()
API_URL = (
    "https://customer-api.open-meteo.com/v1/forecast"
    if _API_KEY
    else "https://api.open-meteo.com/v1/forecast"
)
MAX_ATTEMPTS = 3  # then we fall back to MET Norway rather than keep a driver waiting
HOURLY_VARS = "temperature_2m,wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,weather_code"
CHUNK_SIZE = 80
MAX_WORKERS = 2

_cache = TTLCache(ttl_s=20 * 60)

WMO_TEXT = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Heavy freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain",
    68: "Sleet", 69: "Heavy sleet",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Violent showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Severe thunderstorm with hail",
}


class WeatherError(RuntimeError):
    pass


class _BadRequest(WeatherError):
    """The API rejected our request outright; retrying won't help."""


@dataclass(frozen=True)
class Sample:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float
    temp_f: float
    condition: str
    beyond_forecast: bool


@dataclass(frozen=True)
class PointForecast:
    times: tuple[int, ...]  # unix seconds, UTC
    wind: tuple[float, ...]
    gust: tuple[float, ...]
    rain: tuple[float, ...]
    snow: tuple[float, ...]
    temp: tuple[float, ...]
    code: tuple[int, ...]
    utc_offset_s: int
    tz: str
    source: str = "Open-Meteo"

    def at(self, ts: float) -> Sample:
        """Forecast for the hour nearest to `ts`. Clamps (and flags it) outside the data."""
        times = self.times
        i = bisect_left(times, ts)
        if i == 0:
            idx = 0
        elif i >= len(times):
            idx = len(times) - 1
        else:
            idx = i if times[i] - ts < ts - times[i - 1] else i - 1
        beyond = ts > times[-1] + 1800
        return Sample(
            wind_mph=self.wind[idx],
            gust_mph=self.gust[idx],
            rain_in_hr=self.rain[idx],
            snow_in_hr=self.snow[idx],
            temp_f=self.temp[idx],
            condition=WMO_TEXT.get(self.code[idx], "Unknown"),
            beyond_forecast=beyond,
        )


def _clean(values: list, default: float = 0.0) -> tuple[float, ...]:
    return tuple(default if v is None else float(v) for v in values)


def _parse_location(loc: dict) -> PointForecast:
    h = loc["hourly"]
    rain = [(a or 0.0) + (b or 0.0) for a, b in zip(h["rain"], h["showers"])]
    return PointForecast(
        times=tuple(int(t) for t in h["time"]),
        wind=_clean(h["wind_speed_10m"]),
        gust=_clean(h["wind_gusts_10m"]),
        rain=_clean(rain),
        snow=_clean(h["snowfall"]),
        temp=_clean(h["temperature_2m"]),
        code=tuple(int(c) if c is not None else -1 for c in h["weather_code"]),
        utc_offset_s=int(loc.get("utc_offset_seconds", 0)),
        tz=str(loc.get("timezone_abbreviation") or "UTC"),
    )


def _fetch_chunk(session: requests.Session, chunk: list[tuple[float, float]]) -> list[PointForecast]:
    params = {
        "latitude": ",".join(f"{la:.2f}" for la, _ in chunk),
        "longitude": ",".join(f"{lo:.2f}" for _, lo in chunk),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "temperature_unit": "fahrenheit",
        "timeformat": "unixtime",
        "timezone": "auto",
        "past_days": 1,
        "forecast_days": 5,
    }
    if _API_KEY:
        params["apikey"] = _API_KEY
    last_err: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        wait = float(2**attempt)  # 1, 2, 4 ... seconds between attempts
        try:
            resp = session.get(API_URL, params=params, timeout=30)
            if resp.status_code == 400:
                reason = resp.json().get("reason", "bad request") if resp.content else "bad request"
                raise _BadRequest(f"Open-Meteo rejected the request: {reason}")
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = getattr(resp, "headers", {}).get("Retry-After", "")
                if str(retry_after).isdigit():
                    wait = max(wait, min(float(retry_after), 10.0))
                raise WeatherError(f"Open-Meteo returned HTTP {resp.status_code}")
            resp.raise_for_status()
            data = resp.json()
            locations = data if isinstance(data, list) else [data]
            if len(locations) != len(chunk):
                raise WeatherError("Open-Meteo returned an unexpected number of locations")
            return [_parse_location(loc) for loc in locations]
        except _BadRequest:
            raise
        except (requests.RequestException, WeatherError, KeyError, ValueError) as exc:
            last_err = exc
            log.warning("weather chunk failed (attempt %s): %s", attempt + 1, exc)
            if attempt < MAX_ATTEMPTS - 1:
                time.sleep(wait)
    raise WeatherError(f"Could not load the weather forecast ({last_err}). Try again in a moment.")


def fetch_forecasts(points: list[tuple[float, float]]) -> dict[tuple[float, float], PointForecast]:
    """Forecast for each (lat, lon). Points should already be snapped to the 0.05 degree grid."""
    unique = list(dict.fromkeys(points))
    result: dict[tuple[float, float], PointForecast] = {}
    missing: list[tuple[float, float]] = []
    for p in unique:
        cached = _cache.get(p)
        if cached is not None:
            result[p] = cached
        else:
            missing.append(p)

    if missing:
        try:
            chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]
            with requests.Session() as session, ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                for chunk, forecasts in zip(chunks, pool.map(lambda c: _fetch_chunk(session, c), chunks)):
                    for p, fc in zip(chunk, forecasts):
                        _cache.set(p, fc)
                        result[p] = fc
        except WeatherError as exc:
            log.warning("Open-Meteo unavailable (%s); falling back to MET Norway", exc)

        still_missing = [p for p in missing if p not in result]
        if still_missing:
            from . import weather_metno  # imported late: it imports this module

            for p, fc in weather_metno.fetch_many(still_missing).items():
                _cache.set(p, fc)
                result[p] = fc
    return result