"""Weather risk classification.

This is the single source of truth for the risk rules in the brief. Everything
else (checkpoints, heatmap, departure advisor) calls `assess`, so the map can
never disagree with the table.

Boundary convention
-------------------
The brief's table has shared edge values (0.25 in/hr is the top of Moderate rain
and the bottom of High rain). I read it the way the No Travel column does:
"> 1.00" is No Travel, which means exactly 1.00 is still Severe. So for rain and
snow every band includes its upper edge and the lowest band is strict:

    rain  Low <0.10 | Moderate <=0.25 | High <=0.50 | Severe <=1.00 | No Travel >1.00
    snow  Low <0.5  | Moderate <=1.0  | High <=2.0  | Severe <=3.0  | No Travel >3.0

Wind is stated in whole-mph bands ("25-34", "35-44"...), so a reading of 34.6 mph
belongs to the 25-34 band. Wind therefore uses lower-inclusive thresholds:

    wind  Low <25 | Moderate <35 | High <45 | Severe <55 | No Travel >=55
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


RISK_KEYS = ("low", "moderate", "high", "severe", "no_travel")
RISK_NAMES = ("Low", "Moderate", "High", "Severe", "No travel")

# Load rules from the brief.
HEAVY_LOAD_NO_TRAVEL_LBS = 30_000  # 45-54 mph wind and heavier than this -> No Travel
HEAVY_LOAD_SEVERE_LBS = 40_000  # 35-44 mph wind and heavier than this -> Severe


def classify_wind(mph: float) -> Risk:
    if mph < 25:
        return Risk.LOW
    if mph < 35:
        return Risk.MODERATE
    if mph < 45:
        return Risk.HIGH
    if mph < 55:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def classify_rain(in_per_hr: float) -> Risk:
    if in_per_hr < 0.10:
        return Risk.LOW
    if in_per_hr <= 0.25:
        return Risk.MODERATE
    if in_per_hr <= 0.50:
        return Risk.HIGH
    if in_per_hr <= 1.00:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def classify_snow(in_per_hr: float) -> Risk:
    if in_per_hr < 0.5:
        return Risk.LOW
    if in_per_hr <= 1.0:
        return Risk.MODERATE
    if in_per_hr <= 2.0:
        return Risk.HIGH
    if in_per_hr <= 3.0:
        return Risk.SEVERE
    return Risk.NO_TRAVEL


def apply_load_rules(wind_mph: float, base: Risk, load_lbs: float) -> Risk:
    """Raise the wind risk when the load makes the truck more exposed."""
    if wind_mph >= 55:
        return Risk.NO_TRAVEL
    if 45 <= wind_mph < 55 and load_lbs > HEAVY_LOAD_NO_TRAVEL_LBS:
        return Risk.NO_TRAVEL
    if 35 <= wind_mph < 45 and load_lbs > HEAVY_LOAD_SEVERE_LBS:
        return max(base, Risk.SEVERE)
    return base


@dataclass(frozen=True)
class Assessment:
    level: Risk
    wind: Risk
    rain: Risk
    snow: Risk
    reasons: tuple[str, ...] = field(default_factory=tuple)


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lbs: float) -> Assessment:
    """Overall risk at one checkpoint: the worst of wind, rain and snow."""
    wind_base = classify_wind(wind_mph)
    wind = apply_load_rules(wind_mph, wind_base, load_lbs)
    rain = classify_rain(rain_in_hr)
    snow = classify_snow(snow_in_hr)
    level = max(wind, rain, snow)

    reasons: list[str] = []
    if wind >= Risk.MODERATE:
        text = f"Wind {wind_mph:.0f} mph: {RISK_NAMES[wind]}"
        if wind > wind_base:
            text += f" (a {load_lbs:,.0f} lb load raises it from {RISK_NAMES[wind_base]})"
        reasons.append(text)
    if rain >= Risk.MODERATE:
        reasons.append(f"Rain {rain_in_hr:.2f} in/hr: {RISK_NAMES[rain]}")
    if snow >= Risk.MODERATE:
        reasons.append(f"Snow {snow_in_hr:.2f} in/hr: {RISK_NAMES[snow]}")
    return Assessment(level, wind, rain, snow, tuple(reasons))
