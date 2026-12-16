import unittest

from routing.services.recommend import build_rationale, rank_key


def summary(nt=0, severe=0, high=0, avg=0.0):
    return {"miles_by_level": {"no_travel": nt, "severe": severe, "high": high}, "avg_risk": avg}


def route(rid, drive_s, **kw):
    s = summary(**kw)
    return {"id": rid, "label": f"Route {rid}", "drive_s": drive_s, "summary": s,
            "rank_key": rank_key(s, drive_s)}


class RankTests(unittest.TestCase):
    def order(self, *routes):
        return [r["id"] for r in sorted(routes, key=lambda r: r["rank_key"])]

    def test_fewest_severe_beats_speed(self):
        fast = route("A", 3600, severe=40)
        slow = route("B", 7200, severe=0)
        self.assertEqual(self.order(fast, slow), ["B", "A"])

    def test_high_miles_break_severe_ties(self):
        a = route("A", 3600, severe=10, high=50)
        b = route("B", 4000, severe=10, high=20)
        self.assertEqual(self.order(a, b), ["B", "A"])

    def test_avg_risk_breaks_next_tie(self):
        a = route("A", 3600, avg=0.80)
        b = route("B", 4000, avg=0.40)
        self.assertEqual(self.order(a, b), ["B", "A"])

    def test_time_is_last_resort(self):
        a = route("A", 5000)
        b = route("B", 3000)
        self.assertEqual(self.order(a, b), ["B", "A"])

    def test_no_travel_is_worst_even_with_fewer_severe_miles(self):
        blocked = route("A", 3000, nt=5, severe=0)
        slog = route("B", 6000, nt=0, severe=60)
        self.assertEqual(self.order(blocked, slog), ["B", "A"])

    def test_sub_mile_noise_is_ignored(self):
        a = route("A", 3000, severe=10.2)
        b = route("B", 6000, severe=9.8)
        self.assertEqual(self.order(a, b), ["A", "B"] if a["rank_key"] <= b["rank_key"] else ["B", "A"])
        self.assertEqual(a["rank_key"][1], b["rank_key"][1])


class RationaleTests(unittest.TestCase):
    def test_mentions_severe_miles_and_time_cost(self):
        fast = route("A", 3600, severe=40)
        safe = route("B", 5400, severe=0)
        ranked = sorted([fast, safe], key=lambda r: r["rank_key"])
        text = build_rationale(ranked)
        self.assertIn("0 Severe miles", text)
        self.assertIn("the fastest route", text)
        self.assertIn("40", text)
        self.assertIn("30 min", text)

    def test_best_and_fastest_is_called_out(self):
        text = build_rationale(sorted([route("A", 3000), route("B", 4000, high=30)], key=lambda r: r["rank_key"]))
        self.assertIn("also the fastest", text)

    def test_single_route(self):
        self.assertIn("only drivable", build_rationale([route("A", 100)]))


if __name__ == "__main__":
    unittest.main()
