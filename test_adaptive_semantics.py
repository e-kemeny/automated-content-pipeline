"""10D synthetic joins. No models, media or saved production files."""
import unittest
from copy import deepcopy

from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_semantics import extend
from language_scoring import apply_results, contract, fingerprint
from shared_analysis import create_analysis, signal
from source_identity import canonical
from test_adaptive_discovery import cache


class SemanticJoinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dense = cache([98, 99])
        cls.discovery = discover(cls.dense)
        cls.base = extract(cls.discovery, cls.dense)

    def setUp(self):
        self.shared = create_analysis(self.base["source_video"])
        self.shared["transcript"] = signal([
            dict(start=2, end=6, text=" first words"),
            dict(start=4, end=9, text=" second")], dict(model="fixture"))

    def report(self):
        return extend(self.base, self.discovery, self.dense, self.shared)

    def test_union_context(self):
        c = self.report()["candidates"][0]
        spans = c["intervals"]
        self.assertEqual([s["speech_seconds"] for s in spans.values()], [1, 5, 1])
        self.assertEqual([r["overlap_seconds"] for r in spans["during"]["segments"]], [3, 4])
        self.assertAlmostEqual(c["coverage_changes"]["during_minus_before"], 2/3)
        self.assertEqual(c["coverage_changes"]["after_minus_during"], -.8)

    def test_unavailable_and_empty(self):
        for data, expected in ((None, None), ([], 0)):
            self.shared["transcript"] = signal(data)
            s = self.report()["candidates"][0]["intervals"]["during"]
            self.assertEqual(s["coverage"], expected)
            self.assertIsNone(s["frame_indices"])

    def test_truncated_end(self):
        c = self.report()["candidates"][-1]
        self.assertEqual(c["second"], 98)
        self.assertIsNone(c["intervals"]["after"]["coverage"])
        self.assertIsNone(c["coverage_changes"]["after_minus_during"])

    def test_segment_quality_and_rate(self):
        words = [dict(start=2, end=3, word=" first", probability=.8)]
        self.shared["transcript"]["data"][0]["metadata"] = dict(words=words)
        r = self.report()
        self.assertEqual(r["segments"][0]["words_per_minute"], 30)
        self.assertEqual(r["segments"][0]["segment"]["metadata"]["words"], words)
        self.assertEqual(r["channels"]["transcript"]["provenance"]["model"], "fixture")

    def test_clip_edges(self):
        model = "openai/clip-vit-base-patch32"
        frames = [dict(timestamp=t, label="neutral", model_id=model, winning_score=.6,
                       scores=dict(neutral=dict(zero_shot_score=.6))) for t in (3, 8)]
        self.shared["visual"]["semantic_frames"] = signal(frames, dict(
            video_sha256="a"*64, duration=100, model_id=model, model_revision="fixture"))
        r = self.report()
        self.assertEqual(r["clip_hypotheses"], frames)
        self.assertEqual(r["candidates"][0]["intervals"]["during"]["frame_indices"], [0])
        self.shared["visual"]["semantic_frames"]["provenance"]["video_sha256"] = "b"*64
        with self.assertRaises(ValueError):
            self.report()

    def test_language_join_and_staleness(self):
        rows = self.shared["transcript"]["data"]
        results = [dict(row, segment_index=i, status="scored", scores=dict.fromkeys(
            self.shared["language"], 0), raw_output="fixture", failure_reason=None)
                   for i, row in enumerate(rows)]
        results[1].update(status="inference_error", scores=None, failure_reason="failed")
        spec = contract("fixture")
        self.shared = apply_results(self.shared, results, dict(spec, input_signature=fingerprint(
            dict(contract=spec, transcript=rows))))
        r = self.report()
        self.assertEqual(r["channels"]["reaction"]["status"], "partial")
        self.assertEqual(r["segments"][0]["language"]["reaction"]["score"], 0)
        self.assertIsNone(r["segments"][1]["language"]["reaction"]["score"])
        self.shared["language"]["reaction"]["data"][0]["text"] = "changed"
        with self.assertRaises(ValueError):
            self.report()

    def test_invalid_segments(self):
        for end in (2, 101, float("nan")):
            self.shared["transcript"]["data"][0]["end"] = end
            with self.assertRaises(ValueError):
                self.report()

    def test_identity(self):
        self.shared["source_video"]["sha256"] = "b"*64
        with self.assertRaises(ValueError):
            self.report()

    def test_replay_and_preservation(self):
        original = deepcopy(self.base)
        r = self.report()
        self.assertEqual(canonical(r), canonical(self.report()))
        self.assertEqual(r["evidence"], original)
        self.assertEqual([c["id"] for c in r["candidates"]], [c["id"] for c in original["candidates"]])
        original["candidates"].pop()
        with self.assertRaises(ValueError):
            extend(original, self.discovery, self.dense, self.shared)
