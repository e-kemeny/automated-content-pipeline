"""Synthetic metadata and cached-signal fixtures only."""
import unittest
from copy import deepcopy

from adaptive_benchmark import (benchmark, discovery_metrics, labels, performance,
                                rankings, canonical)
from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_semantics import extend
from adaptive_ranking import build
from adaptive_boundaries import plan
from blind_boundaries import manifests
from dense_observations import build as build_dense
from ranking_ablation import experiment
from recording_review import template
from shared_analysis import create_analysis
from test_adaptive_discovery import cache


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = cache([80, 81])
        full = d["full_observations"]
        full["audio"]["amplitude_rows"][5]["volume"] = 10
        dense = build_dense(full, d["motion_rows"], d["visual"], {}, d["recipe"])
        discovery = discover(dense)
        evidence = extract(discovery, dense)
        shared = create_analysis(evidence["source_video"])
        semantics = extend(evidence, discovery, dense, shared)
        inputs = discovery, dense, evidence, semantics
        ranking = build(*inputs, top_five=True)
        boundaries = plan(*inputs, ranking)
        cls.data = dict(discovery=discovery, dense=dense, evidence=evidence,
                        shared=shared, semantics=semantics, ranking=ranking,
                        ablation=experiment(*inputs), boundaries=boundaries)

    def test_deterministic_missing(self):
        result = benchmark(self.data, "development")
        self.assertEqual(canonical(result), canonical(benchmark(self.data, "development")))
        self.assertEqual(result["discovery"]["expanded"]["event_metrics"]["status"], "unavailable")
        self.assertEqual(result["boundaries"]["preferences"]["status"], "unavailable")
        self.assertEqual(result["performance"]["historical_stages"]["clip"]["status"], "unavailable")
        for row in result["ranking"]["systems"].values():
            self.assertEqual(len(row["selected"]), 5)
            self.assertEqual(row["event_metrics"]["status"], "unavailable")

    def test_budget(self):
        ablation = deepcopy(self.data["ablation"])
        ablation["runs"]["audio"]["top_five_seconds"].pop()
        with self.assertRaises(ValueError):
            rankings(ablation, [], "missing")

    def test_provenance(self):
        data = deepcopy(self.data)
        data["boundaries"]["ranking_sha256"] = "b"*64
        with self.assertRaisesRegex(ValueError, "boundaries"):
            benchmark(data, "development")

    def test_review(self):
        source = self.data["evidence"]["source_video"]
        review = template(source["sha256"], 100, "held_out", "fixture")
        self.assertTrue(labels(review, source, "held_out")[1])
        review["reviewed"] = [dict(start_seconds=0, end_seconds=100)]
        review["events"] = [dict(start_seconds=4, end_seconds=21, event_id="a",
                                 description="fixture", rating=3, certainty="certain")]
        regions, reason = labels(review, source, "held_out")
        metrics = discovery_metrics([5, 20, 35], regions, reason)["event_metrics"]
        self.assertEqual(metrics["duplicate_hits"], [20])
        self.assertEqual(metrics["unmatched_predictions"], [20, 35])
        self.assertEqual(rankings(self.data["ablation"], regions, reason)["systems"]
                         ["frozen"]["event_metrics"], dict(precision_at_k=.2, recall_at_k=1))
        with self.assertRaises(ValueError):
            labels(review, source, "development")
        with self.assertRaises(ValueError):
            labels(review, dict(source, sha256="b"*64), "held_out")

    def test_blind(self):
        key, form = manifests(self.data["boundaries"], 10)
        form["pairs"][0]["preference"] = "tie"
        result = benchmark(dict(self.data, key=key, responses=form), "development")
        self.assertEqual(result["boundaries"]["preferences"]["tie"], 1)
        self.assertEqual(result["boundaries"]["paired"]["setup"]["status"], "unavailable")

    def test_measurement_identity(self):
        row = dict(device="gpu", mode="end_to_end", seconds=1, peak_vram_bytes=10)
        measurements = dict(semantics_sha256="bad", runs=[row])
        channels = self.data["semantics"]["channels"]
        with self.assertRaises(ValueError):
            performance(channels, measurements, "expected")
        measurements["semantics_sha256"] = "expected"
        self.assertEqual(performance(channels, measurements, "expected")["gpu"], [row])
