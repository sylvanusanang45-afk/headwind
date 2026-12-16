"""Route ranking, following the brief's preference order.

    1. fewest Severe miles
    2. fewest High miles
    3. lowest average risk
    4. shortest travel time

Two deliberate additions:

* No Travel miles are compared before anything else. A route that crosses a
  No Travel stretch is not a route you can drive, so it should never beat one
  that doesn't just because it has fewer Severe miles.
* The comparison uses a quantised key (whole miles, 0.01 risk points, whole
  minutes). With checkpoints 10-50 miles apart, differences smaller than that
  are sampling noise, and quantising keeps the ordering transitive, which a
  "within tolerance" comparison would not.
"""
from __future__ import annotations

CRITERIA = ("No Travel miles", "Severe miles", "High miles", "average risk", "travel time")


def rank_key(summary: dict, duration_s: float) -> tuple:
    m = summary["miles_by_level"]
    return (
        round(m["no_travel"]),
        round(m["severe"]),
        round(m["high"]),
        round(summary["avg_risk"], 2),
        round(duration_s / 60),
    )


def _fmt_minutes(seconds: float) -> str:
    mins = int(round(seconds / 60))
    h, m = divmod(mins, 60)
    if h and m:
        return f"{h} h {m} min"
    return f"{h} h" if h else f"{m} min"


def build_rationale(ranked: list[dict]) -> str:
    """Plain-English reason for the pick. `ranked` is best-first.

    When the winner is not the fastest route, the interesting question is "why not
    just take the fast one?", so that is the comparison we explain. When the winner
    is also the fastest, we compare it with the runner-up instead.
    """
    best = ranked[0]
    if len(ranked) == 1:
        return f"{best['label']} was the only drivable option found."

    fastest = min(ranked, key=lambda r: r["drive_s"])
    best_is_fastest = best["id"] == fastest["id"]
    ref = ranked[1] if best_is_fastest else fastest
    ref_desc = "the next best option" if best_is_fastest else "the fastest route"

    a, b = best["rank_key"], ref["rank_key"]
    idx = next((i for i in range(len(a)) if a[i] != b[i]), None)

    if idx is None:
        why = f"{best['label']} and {ref['label']} are effectively tied on weather and time."
    elif idx <= 2:
        noun = ("No Travel", "Severe", "High")[idx]
        why = (
            f"{best['label']} has {a[idx]} {noun} mile{'s' if a[idx] != 1 else ''} "
            f"against {b[idx]} on {ref['label']}, {ref_desc}."
        )
    elif idx == 3:
        why = (
            f"Severe and High mileage is level with {ref['label']}, but {best['label']} has the lower "
            f"average risk ({best['summary']['avg_risk']:.2f} vs {ref['summary']['avg_risk']:.2f})."
        )
    else:
        why = f"Weather risk is level with {ref['label']}, so {best['label']} wins on travel time."

    if best_is_fastest:
        return f"{why} It is also the fastest route."
    extra = best["drive_s"] - fastest["drive_s"]
    return f"{why} The safer pick costs {_fmt_minutes(extra)} more driving than {fastest['label']}."
