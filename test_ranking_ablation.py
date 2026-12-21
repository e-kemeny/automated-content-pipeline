"""Controlled ranking tests with synthetic observations only."""
import unittest

from adaptive_discovery import discover
from adaptive_evidence import extract
from adaptive_ranking import rank
from adaptive_semantics import extend
from ranking_ablation import ABLATIONS, compare, experiment, midranks
from shared_analysis import create_analysis
from source_identity import canonical
from test_adaptive_discovery import cache
from test_adaptive_ranking import candidate


class AblationTests(unittest.TestCase):
    def test_configurations_and_replay(self):
        dense = cache([80, 81])
        discovery = discover(dense)
        evidence = extract(discovery, dense)
        semantics = extend(evidence, discovery, dense, create_analysis(evidence["source_video"]))
        inputs = discovery, dense, evidence, semantics
        report = experiment(*inputs)
        self.assertEqual(canonical(report), canonical(experiment(*inputs)))
        self.assertEqual(len(report["runs"]), 6)
        self.assertEqual(len(report["frozen_audio"]["selected_seconds"]), 5)
        self.assertEqual(report["runs"]["audio"]["top_five_seconds"], [])
        self.assertIsNone(report["runs"]["audio"]["vs_full"]["spearman"])
        for name, run in report["runs"].items():
            self.assertEqual(len(run["ranked"]), 6)
            if name != "full":
                self.assertEqual({k for k, w in run["weights"].items() if w}, set(ABLATIONS[name]))
            if run["effective_weights"]:
                self.assertEqual(len(run["top_five_seconds"]), 5)
                self.assertEqual(len(set(run["effective_weights"].values())), 1)
                self.assertAlmostEqual(sum(run["effective_weights"].values()), 1)

    def test_ties(self):
        run = rank([candidate(i, x) for i, x in enumerate([1, 1, 0])], top_five=True)
        self.assertEqual(midranks(run["ranked"]), {"0": 1.5, "1": 1.5, "2": 3})
        other = rank([candidate(i, x) for i, x in enumerate([1, 2, 0])], top_five=True)
        self.assertAlmostEqual(compare(run, other)["spearman"], 3**.5/2)

    def test_selection_and_direction(self):
        a = rank([candidate(i, int(i == 5)) for i in range(6)], top_five=True)
        b = rank([candidate(i, int(i == 4)) for i in range(6)], top_five=True)
        delta = compare(a, b)
        self.assertEqual(delta["overlap"], 4)
        self.assertEqual(delta["added"], [5])
        self.assertEqual(delta["dropped"], [4])
        self.assertEqual(delta["ranks"][0]["shift"], -3)

    def test_missing_and_constant(self):
        rows = [candidate(i, 1) for i in range(6)]
        rows[0]["intervals"]["during"]["motion"]["count"] = 0
        run = rank(rows, top_five=True)
        self.assertEqual(run["excluded"]["motion"], "incomplete")
        self.assertEqual(run["excluded"]["audio"], "constant")
        self.assertIsNone(compare(run, run)["spearman"])
        with self.assertRaises(ValueError):
            compare(run, rank(rows[:-1], top_five=True))
