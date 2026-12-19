"""Synthetic 10E.1 fixtures only."""
from copy import deepcopy
import unittest

from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_semantics import extend
from evidence_quality import audit, language, speech, stats, visual
from recording_review import template, validate
from semantic_clip import PROMPTS, MODEL_REVISION, classify_logits
from shared_analysis import create_analysis
from source_identity import canonical
from test_adaptive_discovery import cache


class QualityTests(unittest.TestCase):
    def test_distribution(self):
        self.assertEqual(stats([0, 2]), dict(n=2, minimum=0, maximum=2, mean=1,
                         median=1, population_sd=1, unique=2))
        self.assertIsNone(stats([]))
        with self.assertRaises(ValueError):
            stats([float("nan")])

    def test_vectors(self):
        result = language([dict(index=i, scores=dict(humor=x, reaction=1-x,
                           narrative_context=0, relevance=1)) for i, x in enumerate([0, 0, 1])])
        self.assertEqual(result["repeated_rows"], 2)
        self.assertEqual(result["beyond_first"], 1)
        self.assertEqual(result["dimensions"]["humor"]["frequency"], {"0": 2, "1": 1})
        self.assertIsNone(result["pearson"]["relevance/humor"])
        self.assertAlmostEqual(result["pearson"]["humor/reaction"], -1)

    def test_gaps_overlap(self):
        result = speech([dict(start=a, end=b) for a, b in [(1, 4), (2, 3), (6, 7)]], 8)
        self.assertEqual(result["gaps"], [[0, 1], [4, 6], [7, 8]])
        self.assertEqual(result["excess_overlap_seconds"], 1)
        self.assertEqual(result["coverage"], .5)
        self.assertIsNone(speech(None, 8))
        self.assertEqual(speech([], 8)["coverage"], 0)

    def test_clip(self):
        rows = [classify_logits(t, [1]*7) for t in range(2)]
        p = dict(prompts=PROMPTS, model_revision=MODEL_REVISION)
        self.assertEqual(visual(rows, 2, p)["repeated_neighbors"], 1)
        rows[0]["winning_score"] = 1
        with self.assertRaises(ValueError):
            visual(rows, 2, p)

    def test_replay_and_identity(self):
        dense = cache()
        discovery = discover(dense)
        base = extract(discovery, dense)
        shared = create_analysis(base["source_video"])
        report = extend(base, discovery, dense, shared)
        args = (report, discovery, dense, shared)
        result = audit(*args)
        self.assertIsNone(result["clip"])
        self.assertEqual(result["language"]["complete"], 0)
        self.assertEqual(canonical(result), canonical(audit(*args)))
        report["candidates"].pop()
        with self.assertRaises(ValueError):
            audit(*args)
        shared["source_video"]["sha256"] = "b"*64
        with self.assertRaisesRegex(ValueError, "identity"):
            audit(*args)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.doc = template("a"*64, 10, "held_out", "A")
        self.span = dict(start_seconds=0, end_seconds=5)
        self.doc["reviewed"] = [self.span]

    def test_no_events(self):
        self.assertFalse(validate(self.doc)["complete"])
        self.doc["reviewed"].append(dict(start_seconds=5, end_seconds=10))
        self.assertTrue(validate(self.doc)["complete"])
        self.assertNotIn("candidates", self.doc)

    def test_event_bounds(self):
        event = dict(self.span, event_id="x", description="fixture", certainty="uncertain",
                     rating=3, peak_seconds=4, action=self.span)
        self.doc["events"] = [event]
        self.assertEqual(validate(self.doc)["events"], 1)
        for update in (dict(rating=True), dict(peak_seconds=-1), dict(end_seconds=6),
                       dict(payoff=dict(start_seconds=4, end_seconds=7)), dict(certainty="maybe")):
            with self.assertRaises(ValueError):
                validate(dict(self.doc, events=[dict(event, **update)]))

    def test_invalid_source(self):
        doc = deepcopy(self.doc)
        doc["source_video_identity"]["claims"]["sha256"] = "bad"
        with self.assertRaises(ValueError):
            validate(doc)
