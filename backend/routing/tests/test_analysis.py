"""End-to-end test of the analysis pipeline with fake routing and weather (no network)."""
import unittest
from unittest import mock

from routing.services import analysis
from routing.services.geo import METERS_PER_MILE
from routing.services.routing_provider import RawRoute
from routing.services.weather import PointForecast

DEP = 1_800_000_000  # a fixed departure, unix seconds
HOURS = 240


def straight_route(lat_offset: float, miles: float, speed_mph: float = 60.0) -> RawRoute:
    """West-to-east route at roughly 40N; lat_offset nudges it north so routes differ."""
    n = 200
    coords = [(40.0 + lat_offset, -100.0 + i * 0.012) for i in range(n)]
    dist = miles * METERS_PER_MILE
    dur = miles / speed_mph * 3600
    return RawRoute(coords=coords, distance_m=dist, duration_s=dur,
                    step_dist_m=[dist / 2, dist / 2], step_dur_s=[dur / 2, dur / 2],
                    road_m={"I 80": dist})


class FakeOSRM:
    def __init__(self, routes):
        self.routes = routes

    def route(self, waypoints, alternatives):
        return list(self.routes) if len(waypoints) == 2 else [self.routes[0]]


def forecast(wind=5.0, rain=0.0, snow=0.0, storm_lat=None, lat=0.0):
    times = tuple(DEP - 24 * 3600 + h * 3600 for h in range(HOURS))
    w = tuple(wind for _ in times)
    return PointForecast(times, w, w, tuple(rain for _ in times), tuple(snow for _ in times),
                         tuple(30.0 for _ in times), tuple(0 for _ in times), -21600, "CST")


class AnalyzeTests(unittest.TestCase):
    def run_analysis(self, forecast_for_key, **kw):
        routes = [straight_route(0.0, 200), straight_route(0.4, 215), straight_route(0.8, 230)]

        def fake_fetch(points):
            return {p: forecast_for_key(p) for p in points}

        with mock.patch.object(analysis, "fetch_forecasts", fake_fetch), \
             mock.patch.object(analysis, "get_route_options", lambda *a, **k: (routes, [])):
            return analysis.analyze(
                {"lat": 40.0, "lon": -100.0, "label": "A"},
                {"lat": 40.0, "lon": -97.5, "label": "B"},
                DEP, kw.get("load", 35_000), kw.get("interval", "auto"), kw.get("hos", False), osrm=None)

    def test_calm_weather_recommends_fastest(self):
        out = self.run_analysis(lambda k: forecast())
        self.assertEqual(out["recommended_id"], "r1")
        self.assertEqual(len(out["routes"]), 3)
        for r in out["routes"]:
            self.assertEqual(r["summary"]["max_level"], 0)
            self.assertAlmostEqual(r["summary"]["miles_by_level"]["low"], r["distance_mi"], delta=0.5)

    def test_auto_interval_for_200_mile_trip_is_25(self):
        out = self.run_analysis(lambda k: forecast())
        self.assertEqual(out["meta"]["interval_mi"], 25.0)
        miles = [c["mile"] for c in out["routes"][0]["checkpoints"]]
        self.assertEqual(miles[0], 0.0)
        self.assertEqual(miles[1], 25.0)
        self.assertAlmostEqual(miles[-1], out["routes"][0]["distance_mi"], places=1)

    def test_manual_interval(self):
        out = self.run_analysis(lambda k: forecast(), interval=10)
        self.assertEqual(out["meta"]["interval_mi"], 10.0)
        self.assertGreater(len(out["routes"][0]["checkpoints"]), 20)

    def test_storm_on_fastest_route_diverts_recommendation(self):
        # High winds only along the northern-most latitude band shared by routes A (lat 40.0)
        def fc(key):
            return forecast(wind=40.0) if key[0] <= 40.05 else forecast()
        out = self.run_analysis(fc, load=45_000)  # 45k lb at 40 mph -> Severe
        by_id = {r["id"]: r for r in out["routes"]}
        self.assertGreater(by_id["r1"]["summary"]["miles_by_level"]["severe"], 150)
        self.assertEqual(by_id["r2"]["summary"]["miles_by_level"]["severe"], 0)
        self.assertNotEqual(out["recommended_id"], "r1")
        self.assertIn("Severe", out["rationale"])

    def test_same_wind_is_only_high_for_a_light_load(self):
        out = self.run_analysis(lambda k: forecast(wind=40.0), load=20_000)
        self.assertEqual(out["routes"][0]["summary"]["max_level"], 2)

    def test_no_travel_warning(self):
        out = self.run_analysis(lambda k: forecast(wind=60.0))
        self.assertTrue(any("No Travel" in w for w in out["warnings"]))

    def test_heatmap_shape(self):
        out = self.run_analysis(lambda k: forecast())
        heat = out["heat"]
        self.assertEqual(heat["hours"], 49)
        self.assertTrue(all(len(p["s"]) == 49 for p in heat["points"]))

    def test_advisor_finds_a_calmer_window(self):
        # a storm that is over after hour 6
        def storm_forecast(key):
            f = forecast()
            wind = tuple(60.0 if DEP <= t < DEP + 6 * 3600 else 5.0 for t in f.times)
            return PointForecast(f.times, wind, wind, f.rain, f.snow, f.temp, f.code, f.utc_offset_s, f.tz)
        out = self.run_analysis(storm_forecast)
        adv = out["advisor"]
        self.assertEqual(adv["options"][0]["offset_h"], 0)
        self.assertGreater(adv["best_offset_h"], 0)
        self.assertIn("later", adv["message"])

    def test_hos_adds_rest_to_long_trips(self):
        long_routes = [straight_route(0.0, 700), straight_route(0.4, 720), straight_route(0.8, 740)]
        with mock.patch.object(analysis, "fetch_forecasts", lambda pts: {p: forecast() for p in pts}), \
             mock.patch.object(analysis, "get_route_options", lambda *a, **k: (long_routes, [])):
            out = analysis.analyze({"lat": 40, "lon": -100}, {"lat": 40, "lon": -90}, DEP, 30_000, 50, True, None)
        self.assertGreater(out["routes"][0]["rest_s"], 0)

    def test_eta_increases_along_route(self):
        out = self.run_analysis(lambda k: forecast())
        etas = [c["eta"] for c in out["routes"][0]["checkpoints"]]
        self.assertEqual(etas, sorted(etas))

    def test_segments_cover_every_checkpoint(self):
        out = self.run_analysis(lambda k: forecast())
        r = out["routes"][0]
        self.assertEqual(len(r["segments"]), len(r["checkpoints"]))


if __name__ == "__main__":
    unittest.main()
