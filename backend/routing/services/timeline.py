"""Turning driving time into clock time."""
from __future__ import annotations

from bisect import bisect_left

# FMCSA hours-of-service, property-carrying drivers.
BREAK_AFTER_S = 8 * 3600  # 30 minute break required after 8 h of driving
BREAK_LEN_S = 30 * 60
SHIFT_DRIVE_S = 11 * 3600  # 11 h driving limit, then 10 h off duty
RESET_LEN_S = 10 * 3600


def clock_offset(drive_s: float) -> float:
    """Elapsed clock seconds after `drive_s` seconds of driving, rests included.

    No rest is added if the trip (or checkpoint) ends exactly when a rest
    would have started.
    """
    elapsed = 0.0
    remaining = float(drive_s)
    since_break = 0.0
    since_reset = 0.0
    while remaining > 1e-9:
        step = min(remaining, BREAK_AFTER_S - since_break, SHIFT_DRIVE_S - since_reset)
        elapsed += step
        remaining -= step
        since_break += step
        since_reset += step
        if remaining <= 1e-9:
            break
        if since_reset >= SHIFT_DRIVE_S - 1e-9:
            elapsed += RESET_LEN_S
            since_break = since_reset = 0.0
        elif since_break >= BREAK_AFTER_S - 1e-9:
            elapsed += BREAK_LEN_S
            since_break = 0.0
    return elapsed


class DriveClock:
    """Maps distance along a route to driving seconds using the router's step data."""

    def __init__(self, step_dist_m: list[float], step_dur_s: list[float], total_m: float, total_s: float):
        self.total_m = total_m
        self.total_s = total_s
        self._d = [0.0]
        self._t = [0.0]
        for dist, dur in zip(step_dist_m, step_dur_s):
            self._d.append(self._d[-1] + dist)
            self._t.append(self._t[-1] + dur)
        # Router step totals can differ from the headline figures by a rounding hair.
        if self._d[-1] > 0 and self._t[-1] > 0:
            ds, ts = total_m / self._d[-1], total_s / self._t[-1]
            self._d = [x * ds for x in self._d]
            self._t = [x * ts for x in self._t]
        else:
            self._d, self._t = [0.0, total_m], [0.0, total_s]

    def seconds_at(self, dist_m: float) -> float:
        if dist_m <= 0:
            return 0.0
        if dist_m >= self._d[-1]:
            return self._t[-1]
        i = bisect_left(self._d, dist_m)
        d0, d1 = self._d[i - 1], self._d[i]
        t0, t1 = self._t[i - 1], self._t[i]
        return t0 if d1 == d0 else t0 + (t1 - t0) * (dist_m - d0) / (d1 - d0)
