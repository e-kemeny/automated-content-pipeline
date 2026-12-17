"""Synthetic evidence checks without media, inference or human labels."""
import unittest
from copy import deepcopy

from adaptive_discovery import discover
from adaptive_evidence import extract, index_bins, interval
from source_identity import canonical
from test_adaptive_discovery import cache


class EvidenceTests(unittest.TestCase):
    def test_preserve_pool_and_determinism(self):
        dense = cache([80, 81])
        report = discover(dense)
        original = deepcopy(report)
        result = extract(report, dense)
        self.assertEqual(report, original)
        self.assertEqual(report, discover(dense))
        self.assertEqual(canonical(result), canonical(extract(report, dense)))
        self.assertEqual(result["provenance"], report["provenance"])
        self.assertEqual([r["second"] for r in result["candidates"]], [5, 20, 35, 50, 65, 80])
        for a, b in zip(result["candidates"], report["expanded"]):
            self.assertEqual({k: a[k] for k in b if k != "context"},
                             {k: v for k, v in b.items() if k != "context"})

    def test_context(self):
        dense = cache([80, 81])
        row = extract(discover(dense), dense, radius=1, before=3, after=2)["candidates"][-1]
        spans = row["intervals"]
        self.assertEqual([(s["start"], s["end"]) for s in spans.values()],
                         [(76, 79), (79, 82), (82, 84)])
        self.assertEqual(spans["during"]["motion"]["mean"], 2/3)
        self.assertEqual(row["mean_changes"]["during_minus_before"]["motion"], 2/3)
        self.assertEqual(row["mean_changes"]["after_minus_during"]["motion"], -2/3)

    def test_edges(self):
        dense = cache([98, 99])
        rows = extract(discover(dense), dense)["candidates"]
        self.assertEqual(rows[0]["intervals"]["before"]["expected_bins"], 3)
        self.assertEqual(rows[-1]["intervals"]["during"]["end"], 100)
        self.assertIsNone(rows[-1]["intervals"]["after"]["motion"]["mean"])
        self.assertIsNone(rows[-1]["mean_changes"]["after_minus_during"]["audio"])

    def test_alignment_and_scene_edges(self):
        streams = dict(audio=dict(enumerate([0, 4, 4, 0])), motion=dict(enumerate([0, 0, 1, 1])))
        span = interval(0, 4, streams, dict(audio=2, motion=.5), [{"time": 0}, {"time": 4}])
        self.assertEqual(span["scene_times"], [0])
        self.assertEqual(span["cuts_per_second"], .25)
        self.assertEqual(span["audio"]["stddev"], 2)
        self.assertEqual(span["audio"]["peak"], 4)
        self.assertEqual(list(span["paired"]["fractions"].values()), [.25]*4)
        self.assertEqual(span["motion"]["longest_above_median_bins"], 2)

    def test_sparse_isolated(self):
        span = interval(0, 3.2, dict(audio={1: 3, 2: 3}, motion={0: 1, 2: 1}),
                        dict(audio=1, motion=0), [])
        self.assertEqual(span["motion"]["missing_seconds"], [1, 3])
        self.assertEqual(span["motion"]["longest_above_median_bins"], 1)
        self.assertEqual(span["paired"]["count"], 1)
        self.assertEqual(span["paired"]["fractions"]["both"], 1)
        self.assertEqual(span["cuts_per_second"], 0)

    def test_missing_and_zero(self):
        span = interval(0, 1, dict(audio=None, motion={0: 0}), dict(motion=0), None)
        self.assertIsNone(span["audio"]["mean"])
        self.assertEqual(span["motion"]["mean"], 0)
        self.assertIsNone(span["cuts_per_second"])
        self.assertIsNone(span["paired"]["fractions"]["motion_only"])

    def test_constant(self):
        dense = cache()
        report = extract(discover(dense), dense)
        self.assertEqual(report["modalities"]["visual"], "not_analyzed")
        self.assertEqual(report["candidates"][0]["intervals"]["during"]["paired"]["fractions"]["neither"], 1)

    def test_invalid_measurements(self):
        for value in (True, -1, float("inf"), float("nan"), 1.1):
            with self.assertRaises(ValueError):
                index_bins([dict(second=0, score=value)], "score", 2)

    def test_mismatches(self):
        dense = cache()
        for key in ("source_video", "provenance", "expanded"):
            report = discover(deepcopy(dense))
            report[key] = None
            with self.assertRaises(ValueError):
                extract(report, dense)
        report = discover(dense)
        dense["motion_rows"][2]["score"] = .8
        with self.assertRaises(ValueError):
            extract(report, dense)
