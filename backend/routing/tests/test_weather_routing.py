import unittest
from unittest import mock

from routing.services import weather
from routing.services.geo import METERS_PER_MILE
from routing.services.routing_provider import (
    NoRouteError,
    OSRMClient,
    RawRoute,
    RoutingError,
    _parse_route,
    get_route_options,
    via_summary,
)
from routing.services.weather import PointForecast, WeatherError, _fetch_chunk


def hourly(n=6, start=1_800_000_000, wind=10.0, rain=0.0, shower=0.0, snow=0.0):
    return {
        "time": [start + i * 3600 for i in range(n)],
        "temperature_2m": [30.0] * n,
        "wind_speed_10m": [wind] * n,
        "wind_gusts_10m": [wind + 8] * n,
        "rain": [rain] * n,
        "showers": [shower] * n,
        "snowfall": [snow] * n,
        "weather_code": [3] * n,
    }


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status
        self.content = b"x"

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise weather.requests.HTTPError(str(self.status_code))


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None, **kw):
        self.calls.append(params)
        return self.responses.pop(0)


class WeatherParsingTests(unittest.TestCase):
    def loc(self, **kw):
        return {"hourly": hourly(**kw), "utc_offset_seconds": -25200, "timezone_abbreviation": "MST"}

    def test_multi_location_list_response(self):
        sess = FakeSession(FakeResponse([self.loc(wind=12), self.loc(wind=30)]))
        out = _fetch_chunk(sess, [(40.0, -105.0), (41.0, -106.0)])
        self.assertEqual([round(f.wind[0]) for f in out], [12, 30])
        self.assertEqual(out[0].tz, "MST")
        self.assertEqual(out[0].utc_offset_s, -25200)

    def test_single_location_dict_response(self):
        out = _fetch_chunk(FakeSession(FakeResponse(self.loc())), [(40.0, -105.0)])
        self.assertEqual(len(out), 1)

    def test_rain_is_rain_plus_showers_and_nulls_become_zero(self):
        loc = self.loc(rain=0.04, shower=0.03)
        loc["hourly"]["snowfall"][0] = None
        f = _fetch_chunk(FakeSession(FakeResponse(loc)), [(40.0, -105.0)])[0]
        self.assertAlmostEqual(f.rain[0], 0.07)
        self.assertEqual(f.snow[0], 0.0)

    def test_requests_use_us_units_and_unix_time(self):
        sess = FakeSession(FakeResponse(self.loc()))
        _fetch_chunk(sess, [(40.0, -105.0)])
        p = sess.calls[0]
        self.assertEqual((p["wind_speed_unit"], p["precipitation_unit"], p["timeformat"]), ("mph", "inch", "unixtime"))

    def test_bad_request_fails_fast(self):
        sess = FakeSession(FakeResponse({"error": True, "reason": "Latitude must be in range"}, status=400))
        with mock.patch.object(weather.time, "sleep") as sleeper:
            with self.assertRaises(WeatherError) as ctx:
                _fetch_chunk(sess, [(95.0, 0.0)])
        self.assertIn("Latitude", str(ctx.exception))
        sleeper.assert_not_called()

    def test_rate_limit_retries_then_succeeds(self):
        sess = FakeSession(FakeResponse({}, 429), FakeResponse(self.loc()))
        with mock.patch.object(weather.time, "sleep"):
            out = _fetch_chunk(sess, [(40.0, -105.0)])
        self.assertEqual(len(out), 1)


class ForecastLookupTests(unittest.TestCase):
    def setUp(self):
        h = hourly(n=4, start=10_000)
        h["wind_speed_10m"] = [10, 20, 30, 40]
        self.fc = weather._parse_location({"hourly": h, "utc_offset_seconds": 0, "timezone_abbreviation": "UTC"})

    def test_nearest_hour(self):
        self.assertEqual(self.fc.at(10_000 + 3600 + 100).wind_mph, 20)
        self.assertEqual(self.fc.at(10_000 + 3600 + 2000).wind_mph, 30)

    def test_clamps_and_flags_past_the_end(self):
        s = self.fc.at(10_000 + 10 * 3600)
        self.assertEqual(s.wind_mph, 40)
        self.assertTrue(s.beyond_forecast)
        self.assertFalse(self.fc.at(10_000 + 3 * 3600).beyond_forecast)

    def test_before_start_uses_first_hour(self):
        self.assertEqual(self.fc.at(0).wind_mph, 10)

    def test_condition_text(self):
        self.assertEqual(self.fc.at(10_000).condition, "Overcast")


# ---------------------------------------------------------------- routing ----

def line(lat_mid, n=60, west=-100.0, east=-95.0, lat0=40.0):
    """Route from (lat0, west) to (lat0, east) bowing out to lat_mid in the middle."""
    coords = []
    for i in range(n):
        t = i / (n - 1)
        bow = 4 * t * (1 - t)  # 0 at ends, 1 in the middle
        coords.append((lat0 + (lat_mid - lat0) * bow, west + (east - west) * t))
    return coords


def raw(coords, miles):
    dist = miles * METERS_PER_MILE
    return RawRoute(coords, dist, dist / 26.8, [dist], [dist / 26.8], {"I 80": dist})


class ScriptedClient:
    def __init__(self, alternatives, via_results):
        self.alternatives, self.via_results, self.via_calls = alternatives, list(via_results), 0

    def route(self, waypoints, alternatives):
        if len(waypoints) == 2:
            return list(self.alternatives)
        self.via_calls += 1
        res = self.via_results.pop(0)
        if isinstance(res, Exception):
            raise res
        return [res]


class RouteOptionTests(unittest.TestCase):
    O, D = (40.0, -100.0), (40.0, -95.0)

    def test_three_from_osrm_alternatives_needs_no_via_calls(self):
        alts = [raw(line(40.0), 240), raw(line(41.5), 260), raw(line(38.5), 270)]
        client = ScriptedClient(alts, [])
        routes, warnings = get_route_options(client, self.O, self.D)
        self.assertEqual(len(routes), 3)
        self.assertEqual(warnings, [])
        self.assertEqual(client.via_calls, 0)

    def test_duplicate_alternatives_are_dropped(self):
        a = raw(line(40.0), 240)
        dup = raw(line(40.0), 241)
        routes, _ = get_route_options(ScriptedClient([a, dup], [RoutingError("x")] * 4), self.O, self.D)
        self.assertEqual(len(routes), 1)

    def test_via_fallback_fills_to_three_and_sorts_by_time(self):
        main = raw(line(40.0), 240)
        left = raw(line(41.6), 262)
        right = raw(line(38.4), 258)
        client = ScriptedClient([main], [left, right])
        routes, warnings = get_route_options(client, self.O, self.D)
        self.assertEqual(len(routes), 3)
        self.assertEqual(warnings, [])
        durations = [r.duration_s for r in routes]
        self.assertEqual(durations, sorted(durations))

    def test_absurd_detours_are_rejected_with_a_warning(self):
        main = raw(line(40.0), 240)
        silly = raw(line(44.0), 600)  # 2.5x longer
        client = ScriptedClient([main], [silly, silly, silly, silly])
        routes, warnings = get_route_options(client, self.O, self.D)
        self.assertEqual(len(routes), 1)
        self.assertTrue(any("Only 1 distinct route" in w for w in warnings))

    def test_no_route_error_propagates_from_primary_call(self):
        class Boom:
            def route(self, *a, **k):
                raise NoRouteError("nope")
        with self.assertRaises(NoRouteError):
            get_route_options(Boom(), self.O, self.D)


class OSRMParseTests(unittest.TestCase):
    def test_parse_route_extracts_steps_and_road_names(self):
        payload = {
            "distance": 30_000.0,
            "duration": 1200.0,
            "geometry": {"coordinates": [[-100.0, 40.0], [-99.9, 40.0], [-99.8, 40.0]]},
            "legs": [{"steps": [
                {"distance": 20_000.0, "duration": 800.0, "name": "Interstate 80", "ref": "I 80"},
                {"distance": 10_000.0, "duration": 400.0, "name": "Main Street", "ref": ""},
            ]}],
        }
        r = _parse_route(payload)
        self.assertEqual(r.coords[0], (40.0, -100.0))  # swapped to (lat, lon)
        self.assertEqual(r.step_dist_m, [20_000.0, 10_000.0])
        self.assertEqual(via_summary(r), "I 80, Main Street")

    def test_via_summary_ignores_tiny_roads(self):
        r = RawRoute([(0, 0), (0, 1)], 100_000, 3600, road_m={"I 80": 98_000, "Elm St": 500})
        self.assertEqual(via_summary(r), "I 80")

    def test_client_maps_noroute_status(self):
        client = OSRMClient("http://example.invalid")
        client.session = FakeSession(FakeResponse({"code": "NoRoute", "message": "x"}, status=400))
        with self.assertRaises(NoRouteError):
            client.route([(40, -100), (41, -101)], alternatives=True)

    def test_client_reports_unreachable_router(self):
        client = OSRMClient("http://example.invalid")
        client.session = FakeSession(FakeResponse({}, 503), FakeResponse({}, 503))
        with self.assertRaises(RoutingError):
            client.route([(40, -100), (41, -101)], alternatives=True)


if __name__ == "__main__":
    unittest.main()
