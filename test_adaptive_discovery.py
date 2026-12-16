"""Synthetic 10B checks, no media access."""
from copy import deepcopy
import unittest

import dense_observations as dense
from adaptive_discovery import discover, evaluate, motion_peaks
from dense_to_shared import adapt
from gameplay_events import create_template
from shared_analysis import signal
from test_gameplay_events import add_event
from test_observation_persistence import fixture


def rows(times=(), duration=100):
    return [dict(second=t, score=int(t in times), normalized_score=int(t in times))
            for t in range(duration)]


def cache(times=()):
    full = fixture()
    full["source_video"]["duration_seconds"] = 100
    full["source_identity"]["media"]["duration_seconds"] = 100
    full["audio"].update(sample_count=1600000,
                         amplitude_rows=[dict(second=t, volume=0) for t in range(100)],
                         score_rows=[dict(second=t, spike=0, score=0) for t in range(5, 100)])
    return dense.build(full, rows(times), signal(), {}, dict(version=1))


class DiscoveryTests(unittest.TestCase):
    def test_quiet_motion_and_budget(self):
        data = cache([80, 81, 97, 98])
        original = deepcopy(data)
        report = discover(data)
        self.assertEqual(data, original)
        self.assertEqual(report, discover(data))
        self.assertEqual(report["equal_budget_seconds"], [5, 20, 35, 80, 97])
        self.assertEqual(report["counts"]["expanded"], 7)
        self.assertEqual(report["audio"], adapt(data, "fixture.mp4", "dense.json")["candidate_windows"]["data"])
        self.assertEqual([p["audio"] for p in report["expanded"] if "audio" in p], report["audio"])
        self.assertNotIn("evaluation", report)

    def test_attachment_preserves_anchor_and_motion_time(self):
        report = discover(cache([8, 9]))
        first = report["expanded"][0]
        self.assertEqual((first["second"], first["route"], first["motion"][0]["second"]), (5, "both", 8))
        self.assertEqual(report["counts"]["merged"], 1)
        self.assertEqual(report["equal_budget_seconds"], [5, 20, 35, 50, 65])

    def test_temporal_context(self):
        pool = discover(cache([98, 99]), before=7, after=3)["expanded"]
        start, end = pool[0]["context"], pool[-1]["context"]
        self.assertEqual((start["start"], start["end"], end["end"]), (0, 8, 100))
        self.assertEqual(len(start["audio"]["data"]), 8)
        self.assertEqual(len(start["scene"]["data"]), 3)
        self.assertEqual(end["scene"], dict(status="analyzed", data=[]))
        self.assertEqual(end["motion"]["data"][-1]["second"], 99)

    def test_no_motion_only_audio(self):
        report = discover(cache())
        self.assertEqual(report["motion_status"], "constant")
        self.assertTrue(all(p["route"] == "audio" for p in report["expanded"]))

    def test_gaps_scene_cuts_and_spikes(self):
        for data, scenes in ((None, []), ([], []), (rows([5]), []),
                             (rows([5, 6]), [{"time": 6.1}]),
                             ([r for r in rows([4, 6]) if r["second"] != 5], [])):
            self.assertEqual(motion_peaks(data, scenes, 100)[0], [])

    def test_tie_suppression_and_limit(self):
        data = rows([3, 4, 8, 9, 30, 31])
        self.assertEqual([p["second"] for p in motion_peaks(data, [], 100)[0]], [3, 30])
        self.assertEqual([p["second"] for p in motion_peaks(data, [], 100, 5, 2)[0]], [3, 8])

    def test_invalid_and_short(self):
        for t in (-1, 100, 1.5, True):
            with self.assertRaises(ValueError):
                motion_peaks([dict(second=t, score=1)], [], 100)
        with self.assertRaises(ValueError):
            motion_peaks([dict(second=0, score=float("nan"))], [], 1)
        with self.assertRaisesRegex(ValueError, "five"):
            discover(dense.build(fixture(), rows([], 7), signal(), {}, {}))

    def test_identity_and_provenance(self):
        data = cache()
        for key in ("source_video", "candidate_windows"):
            shared = adapt(data, "fixture.mp4", "dense.json")
            if key == "source_video":
                shared[key]["sha256"] = "c"*64
            else:
                shared[key]["provenance"]["dense_content_sha256"] = "c"*64
            with self.assertRaises(ValueError):
                discover(data, shared)

    def test_10a_synthetic_comparison(self):
        data = cache([80, 81])
        labels = create_template(adapt(data, "fixture.mp4", "dense.json"))
        add_event(labels, "synthetic", 80, 81, "exact_interval")
        result = evaluate(discover(data), labels)
        self.assertEqual(result["audio"]["true_positives"], 0)
        self.assertEqual(result["expanded"]["additional_regions"], [(80, 81)])
        self.assertEqual(result["equal"]["predictions"], 5)
        self.assertEqual(result["equal"]["true_positives"], 1)
