import unittest

from routing.services.risk import (
    Risk,
    apply_load_rules,
    assess,
    classify_rain,
    classify_snow,
    classify_wind,
)


class WindTests(unittest.TestCase):
    def test_bands(self):
        cases = {0: Risk.LOW, 24.9: Risk.LOW, 25: Risk.MODERATE, 34: Risk.MODERATE,
                 34.6: Risk.MODERATE, 35: Risk.HIGH, 44: Risk.HIGH, 45: Risk.SEVERE,
                 54: Risk.SEVERE, 54.9: Risk.SEVERE, 55: Risk.NO_TRAVEL, 80: Risk.NO_TRAVEL}
        for mph, expected in cases.items():
            with self.subTest(mph=mph):
                self.assertEqual(classify_wind(mph), expected)


class PrecipTests(unittest.TestCase):
    def test_rain_bands(self):
        cases = {0: Risk.LOW, 0.099: Risk.LOW, 0.10: Risk.MODERATE, 0.25: Risk.MODERATE,
                 0.26: Risk.HIGH, 0.50: Risk.HIGH, 0.51: Risk.SEVERE, 1.00: Risk.SEVERE,
                 1.01: Risk.NO_TRAVEL}
        for v, expected in cases.items():
            with self.subTest(rain=v):
                self.assertEqual(classify_rain(v), expected)

    def test_snow_bands(self):
        cases = {0: Risk.LOW, 0.49: Risk.LOW, 0.5: Risk.MODERATE, 1.0: Risk.MODERATE,
                 1.01: Risk.HIGH, 2.0: Risk.HIGH, 2.01: Risk.SEVERE, 3.0: Risk.SEVERE,
                 3.01: Risk.NO_TRAVEL}
        for v, expected in cases.items():
            with self.subTest(snow=v):
                self.assertEqual(classify_snow(v), expected)


class LoadRuleTests(unittest.TestCase):
    def test_55_is_no_travel_for_any_load(self):
        self.assertEqual(assess(55, 0, 0, 0).level, Risk.NO_TRAVEL)
        self.assertEqual(assess(60, 0, 0, 5_000).level, Risk.NO_TRAVEL)

    def test_45_to_54_heavy_is_no_travel(self):
        self.assertEqual(assess(50, 0, 0, 30_001).level, Risk.NO_TRAVEL)
        self.assertEqual(assess(45, 0, 0, 45_000).level, Risk.NO_TRAVEL)

    def test_45_to_54_at_or_under_30k_stays_severe(self):
        self.assertEqual(assess(50, 0, 0, 30_000).level, Risk.SEVERE)
        self.assertEqual(assess(50, 0, 0, 10_000).level, Risk.SEVERE)

    def test_35_to_44_over_40k_is_severe(self):
        self.assertEqual(assess(40, 0, 0, 40_001).level, Risk.SEVERE)
        self.assertEqual(assess(35, 0, 0, 80_000).level, Risk.SEVERE)

    def test_35_to_44_at_or_under_40k_stays_high(self):
        self.assertEqual(assess(40, 0, 0, 40_000).level, Risk.HIGH)
        self.assertEqual(assess(44.9, 0, 0, 20_000).level, Risk.HIGH)

    def test_load_does_not_touch_light_wind(self):
        self.assertEqual(assess(30, 0, 0, 80_000).level, Risk.MODERATE)
        self.assertEqual(assess(10, 0, 0, 80_000).level, Risk.LOW)

    def test_load_rules_never_lower_risk(self):
        self.assertEqual(apply_load_rules(40, Risk.NO_TRAVEL, 50_000), Risk.NO_TRAVEL)


class CombinedTests(unittest.TestCase):
    def test_worst_condition_wins(self):
        a = assess(wind_mph=10, rain_in_hr=0.3, snow_in_hr=2.5, load_lbs=20_000)
        self.assertEqual((a.wind, a.rain, a.snow), (Risk.LOW, Risk.HIGH, Risk.SEVERE))
        self.assertEqual(a.level, Risk.SEVERE)

    def test_calm_day_has_no_reasons(self):
        a = assess(5, 0, 0, 40_000)
        self.assertEqual(a.level, Risk.LOW)
        self.assertEqual(a.reasons, ())

    def test_reason_mentions_load_adjustment(self):
        a = assess(41, 0, 0, 45_000)
        self.assertTrue(any("45,000 lb" in r for r in a.reasons))


if __name__ == "__main__":
    unittest.main()
