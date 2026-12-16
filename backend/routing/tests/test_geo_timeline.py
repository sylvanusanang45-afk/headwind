import unittest

from routing.services.geo import (
    METERS_PER_MILE,
    cumulative_distances,
    haversine_m,
    overlap_fraction,
    point_at,
    slice_path,
    snap,
)
from routing.services.timeline import DriveClock, clock_offset

H = 3600


class GeoTests(unittest.TestCase):
    def test_haversine_one_degree_of_latitude(self):
        self.assertAlmostEqual(haversine_m(40, -100, 41, -100) / 1000, 111.19, delta=0.2)

    def test_point_at_interpolates(self):
        coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
        cum = cumulative_distances(coords)
        lat, lon = point_at(coords, cum, cum[-1] / 2)
        self.assertAlmostEqual(lon, 1.0, places=3)
        self.assertEqual(point_at(coords, cum, -5), coords[0])
        self.assertEqual(point_at(coords, cum, cum[-1] + 5), coords[-1])

    def test_slice_path_ends_match_requested_distances(self):
        coords = [(0.0, i * 0.1) for i in range(21)]
        cum = cumulative_distances(coords)
        path = slice_path(coords, cum, cum[-1] * 0.25, cum[-1] * 0.75)
        self.assertAlmostEqual(path[0][1], 0.5, places=3)
        self.assertAlmostEqual(path[-1][1], 1.5, places=3)

    def test_snap_is_stable_on_grid(self):
        self.assertEqual(snap(40.7608), 40.75)
        self.assertEqual(snap(-111.891), -111.9)
        self.assertEqual(snap(snap(40.7608)), snap(40.7608))

    def test_overlap_fraction(self):
        a = [(40.0, -100.0 + i * 0.05) for i in range(100)]
        b = [(40.0, -100.0 + i * 0.05) for i in range(100)]
        c = [(41.0, -100.0 + i * 0.05) for i in range(100)]
        self.assertGreater(overlap_fraction(a, b), 0.99)
        self.assertLess(overlap_fraction(a, c), 0.05)


class ClockTests(unittest.TestCase):
    def test_no_rest_on_short_drive(self):
        self.assertEqual(clock_offset(5 * H), 5 * H)

    def test_no_rest_added_if_drive_ends_at_limit(self):
        self.assertEqual(clock_offset(8 * H), 8 * H)

    def test_thirty_minute_break_after_eight_hours(self):
        self.assertEqual(clock_offset(9 * H), 9 * H + 1800)

    def test_ten_hour_reset_after_eleven_hours(self):
        # 8h + 30m break + 3h = 11h driving, then 10h off, then 1h more
        self.assertEqual(clock_offset(12 * H), 12 * H + 1800 + 10 * H)

    def test_monotonic(self):
        vals = [clock_offset(x * 600) for x in range(0, 400)]
        self.assertEqual(vals, sorted(vals))


class DriveClockTests(unittest.TestCase):
    def test_interpolates_between_steps(self):
        # 10 km at 100 s, then 10 km at 300 s
        clock = DriveClock([10_000, 10_000], [100, 300], 20_000, 400)
        self.assertEqual(clock.seconds_at(0), 0)
        self.assertAlmostEqual(clock.seconds_at(5_000), 50)
        self.assertAlmostEqual(clock.seconds_at(15_000), 250)
        self.assertAlmostEqual(clock.seconds_at(99_999), 400)

    def test_scales_to_headline_totals(self):
        clock = DriveClock([10_000, 10_000], [100, 300], 20_000, 440)
        self.assertAlmostEqual(clock.seconds_at(20_000), 440)

    def test_falls_back_to_constant_speed_without_steps(self):
        clock = DriveClock([], [], 30 * METERS_PER_MILE, 1800)
        self.assertAlmostEqual(clock.seconds_at(15 * METERS_PER_MILE), 900)


if __name__ == "__main__":
    unittest.main()
