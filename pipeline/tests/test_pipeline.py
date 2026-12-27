import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from common import assign_round, dbscan, timing_stats


class TestClustering(unittest.TestCase):
    def test_two_clusters_and_noise(self):
        pts = [(0, 0), (100, 0), (0, 100), (5000, 5000), (5100, 5000),
               (5000, 5100), (2500, 2500)]
        clusters = dbscan(pts, eps=700, min_points=3)
        self.assertEqual(len(clusters), 2)
        self.assertEqual(sorted(len(c) for c in clusters), [3, 3])

    def test_chain_merges(self):
        pts = [(i * 600, 0) for i in range(6)]
        clusters = dbscan(pts, eps=700, min_points=2)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(len(clusters[0]), 6)

    def test_empty(self):
        self.assertEqual(dbscan([], eps=700, min_points=3), [])


class TestTiming(unittest.TestCase):
    def test_ready_at_round_start(self):
        stats = timing_stats([-20, -5, 0, 10, 40])
        self.assertEqual(stats["n"], 5)
        self.assertEqual(stats["ready_at_round_start_pct"], 60.0)
        self.assertEqual(stats["median_s"], 0)

    def test_empty(self):
        self.assertIsNone(timing_stats([]))


class TestRoundAssignment(unittest.TestCase):
    def test_assign(self):
        starts = [100, 200, 300]
        self.assertEqual(assign_round(starts, 50), -1)
        self.assertEqual(assign_round(starts, 100), 0)
        self.assertEqual(assign_round(starts, 250), 1)
        self.assertEqual(assign_round(starts, 999), 2)


if __name__ == "__main__":
    unittest.main()


class TestParseEventsMultiGame(unittest.TestCase):
    """Regression: rounds of a non-target map in the same series must not
    be attributed to the previous Haven/Lotus game (seriesState carries
    every game in the series)."""

    def test_rounds_not_duplicated_across_maps(self):
        import collections
        import aggregate

        def env(t, et, actor_id, games):
            return {"occurredAt": t, "events": [{
                "type": et, "actor": {"id": actor_id},
                "seriesState": {"games": games}}]}

        def game(gid, map_name):
            return {"id": gid, "map": {"name": map_name, "bounds": {}},
                    "teams": [
                        {"id": "1", "side": "defender", "players": [
                            {"id": "11", "character": {"name": "cypher"}}]},
                        {"id": "2", "side": "attacker", "players": [
                            {"id": "22", "character": {"name": "jett"}}]}]}

        haven, corrode = game("g-haven", "haven"), game("g-corr", "corrode")
        both = [haven, corrode]
        feed = [
            env("2026-01-01T00:00:00Z", "game-started-round", "g-haven", both),
            env("2026-01-01T00:00:29Z", "round-ended-freezetime", "round-1", both),
            env("2026-01-01T00:02:00Z", "game-ended-round", "g-haven", both),
            env("2026-01-01T01:00:00Z", "game-started-round", "g-corr", both),
            env("2026-01-01T01:00:29Z", "round-ended-freezetime", "round-1", both),
            env("2026-01-01T01:02:00Z", "game-ended-round", "g-corr", both),
        ]
        original = aggregate.stream_jsonl_zst
        aggregate.stream_jsonl_zst = lambda path, f=None: iter(feed)
        try:
            rounds, plants, bounds = aggregate.parse_events(
                "unused", {"g-haven": {"map": "haven"}}, collections.Counter())
        finally:
            aggregate.stream_jsonl_zst = original
        self.assertEqual(list(rounds), ["g-haven"])
        self.assertEqual(len(rounds["g-haven"]), 1)


class TestFixedRadiusHotspots(unittest.TestCase):
    def test_exact_radius_claim(self):
        from common import fixed_radius_hotspots
        pts = [(0, 0, "r1"), (100, 0, "r2"), (0, 100, "r3"),
               (5000, 5000, "r4"), (5100, 5000, "r5"), (5000, 5100, "r6"),
               (2500, 2500, "r7")]
        found = fixed_radius_hotspots(pts, radius=500, min_rounds=3)
        self.assertEqual(len(found), 2)
        for cx, cy, idx in found:
            for i in idx:
                self.assertLessEqual(((pts[i][0]-cx)**2 + (pts[i][1]-cy)**2) ** .5, 500)
            self.assertEqual(len({pts[i][2] for i in idx}), 3)


class TestAimStats(unittest.TestCase):
    def test_consistent_facing(self):
        from common import aim_stats
        stats = aim_stats([(1, 0), (1, 0.05), (0.99, -0.05), (-1, 0)])
        self.assertEqual(stats["rounds"], 4)
        self.assertEqual(stats["within_15deg_rounds"], 3)
        self.assertEqual(stats["within_15deg_pct"], 75.0)
        self.assertGreater(stats["mean_dx"], 0.99)

    def test_empty_and_zero_vectors(self):
        from common import aim_stats
        self.assertIsNone(aim_stats([]))
        self.assertIsNone(aim_stats([(0, 0)]))
