"""Synthetic offline ranking checks."""
import unittest

from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_ranking import FEATURES, build, rank
from adaptive_semantics import extend
from shared_analysis import create_analysis
from test_adaptive_discovery import cache


def candidate(t, x):
    span = dict(expected_bins=4, audio=dict(count=4, mean=x*100),
                motion=dict(count=4, mean=x/4, longest_above_median_bins=x),
                paired=dict(count=4, fractions=dict(both=x/4)))
    return dict(id=str(t), second=t, route="audio", intervals=dict(during=span))


class RankingTests(unittest.TestCase):
    def test_normalization(self):
        rows = rank([candidate(t, t) for t in (1, 2, 3)])["ranked"]
        self.assertEqual([r["score"] for r in rows], [1, .5, 0])
        self.assertEqual(rows[1]["contributions"], dict.fromkeys(FEATURES, .125))

    def test_constant_abstention(self):
        result = rank([candidate(3, 1), candidate(1, 1)], top_five=True)
        self.assertEqual(result["top_five_seconds"], [])
        self.assertIsNone(result["ranked"][0]["score"])
        self.assertEqual(result["excluded"]["audio"], "constant")

    def test_partial(self):
        rows = [candidate(1, 0), candidate(2, 3)]
        rows[0]["intervals"]["during"]["motion"]["count"] = 3
        rows[0]["intervals"]["during"]["paired"]["count"] = 3
        result = rank(rows)
        self.assertEqual(result["effective_weights"], {"audio": 1})
        self.assertEqual(result["excluded"]["joint"], "incomplete")
        self.assertEqual(result["ranked"][1]["raw"]["audio"], 0)

    def test_ties(self):
        rows = [candidate(i, i % 2) for i in range(6)]
        result = rank(rows, top_five=True)
        self.assertEqual(result, rank(rows[::-1], top_five=True))
        self.assertEqual(result["top_five_seconds"], [1, 3, 5, 0, 2])
        self.assertEqual(len(result["ranked"]), 6)

    def test_weights(self):
        for x in (-1, float("nan"), float("inf"), True, 0):
            with self.assertRaises(ValueError):
                rank([], dict.fromkeys(FEATURES, x))
        with self.assertRaises(ValueError):
            rank([], {"audio": 1})
        weights = dict(audio=3, motion=1, continuity=0, joint=0)
        self.assertEqual(rank([candidate(1, 1), candidate(2, 2)], weights)["effective_weights"],
                         dict(audio=.75, motion=.25))

    def test_preservation_and_mismatch(self):
        dense = cache([80, 81])
        discovery = discover(dense)
        evidence = extract(discovery, dense)
        semantics = extend(evidence, discovery, dense, create_analysis(evidence["source_video"]))
        result = build(discovery, dense, evidence, semantics)
        self.assertCountEqual([r["id"] for r in result["ranked"]],
                              [r["id"] for r in discovery["expanded"]])
        semantics["candidates"].pop()
        with self.assertRaises(ValueError):
            build(discovery, dense, evidence, semantics)
