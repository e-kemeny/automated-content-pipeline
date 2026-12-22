"""Synthetic boundary checks without media."""
import unittest

from adaptive_boundaries import plan, propose
from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_ranking import build
from adaptive_semantics import extend
from shared_analysis import create_analysis
from source_identity import canonical
from test_adaptive_discovery import cache


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.audio = dict.fromkeys(range(50), 2)
        self.motion = dict.fromkeys(range(50), 0)

    def clip(self, t=20, duration=50, cuts=(), **options):
        return propose(t, duration, self.audio, self.motion, cuts,
                       dict(audio=1, motion=.5), **options)

    def test_fixed_and_scene_alone(self):
        row = self.clip(cuts=[17, 23])
        self.assertEqual(row["proposed"], dict(start=10, end=25, duration=15))
        self.assertEqual(row["status"], "fallback")

    def test_quiet_and_scene(self):
        for i in (14, 15, 24, 25):
            self.audio[i] = 0
        row = self.clip(cuts=[14.5, 22])
        self.assertEqual(row["proposed"], dict(start=14.5, end=25, duration=10.5))
        self.assertEqual(row["heuristic_regions"]["action"], [16, 24])
        self.assertEqual(self.clip(quiet=3)["proposed"]["start"], 10)
        self.motion[15] = 1
        self.assertEqual(self.clip()["proposed"]["start"], 10)

    def test_missing_does_not_bridge(self):
        del self.audio[18]
        self.audio[15] = self.audio[16] = 0
        self.assertIn("missing", self.clip()["start_decision"]["reason"])
        self.motion = None
        self.assertIsNone(self.clip()["heuristic_regions"])
        self.assertEqual(self.clip()["proposed"]["duration"], 15)

    def test_edges_and_constraints(self):
        for t in range(50):
            for minimum, maximum in [(8, 25), (3, 4), (6, 6)]:
                p = self.clip(t, 49.5, minimum=minimum, maximum=maximum,
                              lookback=9, lookahead=8)["proposed"]
                self.assertTrue(max(0, t-9) <= p["start"] <= t < p["end"] <= min(49.5, t+8))
                self.assertTrue(minimum <= p["duration"] <= maximum)

    def test_infeasible(self):
        self.assertIsNone(self.clip(0, 4)["proposed"])
        self.assertEqual(self.clip(lookback=1, lookahead=2)["status"], "infeasible")
        for options in (dict(quiet=0), dict(maximum=3), dict(audio_factor=float("nan"))):
            with self.assertRaises(ValueError):
                self.clip(**options)

    def test_replay_preserves_ranking_and_reports_overlap(self):
        dense = cache([80, 81])
        discovery = discover(dense)
        evidence = extract(discovery, dense)
        semantics = extend(evidence, discovery, dense, create_analysis(evidence["source_video"]))
        inputs = discovery, dense, evidence, semantics
        ranking = build(*inputs, top_five=True)
        result = plan(*inputs, ranking, minimum=20)
        self.assertTrue(result["overlaps"])
        self.assertEqual(canonical(result), canonical(plan(*inputs, ranking, minimum=20)))
        self.assertEqual([r["id"] for r in result["candidates"]], [r["id"] for r in ranking["ranked"]])
        ranking["ranked"].pop()
        with self.assertRaises(ValueError):
            plan(*inputs, ranking)
