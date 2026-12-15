"""Synthetic selection and human event documents only."""
from copy import deepcopy
import unittest

from evaluate_candidate_events import compare
from gameplay_events import create_template
from test_gameplay_events import add_event, analysis_fixture


class CandidateEvents(unittest.TestCase):
    def setUp(self):
        self.analysis = analysis_fixture()
        self.labels = create_template(self.analysis)

    def test_duplicate_predictions_and_cotimed_labels(self):
        for name in ("b", "a"):
            add_event(self.labels, name, 5, 5, "exact_point")
        result = compare(self.analysis, self.labels)
        self.assertEqual(result["regions"][0]["event_ids"], ["a", "b"])
        self.assertEqual((result["precision"], result["recall"]), (0.5, 1))

    def test_overlapping_regions_earliest_end_first_and_inclusive(self):
        add_event(self.labels, "wide", 3, 9, "exact_interval")
        add_event(self.labels, "early", 2, 5, "exact_interval")
        self.analysis["candidate_windows"]["data"][1]["second"] = 9
        result = compare(self.analysis, self.labels)
        self.assertEqual(result["matches"], [(5, (2, 5)), (9, (3, 9))])
        self.labels["candidates"][0]["events"].reverse()
        self.assertEqual(result, compare(self.analysis, self.labels))

    def test_window_overlap_alone_is_not_a_hit(self):
        add_event(self.labels, "later", 6, 7, "exact_interval")
        result = compare(self.analysis, self.labels)
        self.assertEqual(result["false_negatives"], 1)
        self.assertEqual(result["false_positives"], 2)

    def test_imprecise_and_uncertain_excluded(self):
        add_event(self.labels, "coarse")
        add_event(self.labels, "maybe", 5, 5, "exact_point")["certainty"] = "uncertain"
        result = compare(self.analysis, self.labels)
        self.assertEqual(result["excluded_event_ids"], ["coarse", "maybe"])
        self.assertEqual(result["true_positives"], 0)

    def test_empty_inputs(self):
        self.analysis["candidate_windows"]["data"] = []
        result = compare(self.analysis, self.labels)
        self.assertEqual((result["precision"], result["recall"], result["f1"]), (0, 0, 0))
        add_event(self.labels, "miss", 5, 5, "exact_point")
        self.assertEqual(compare(self.analysis, self.labels)["unmatched"], [(5, 5)])

    def test_invalid_or_missing_anchor(self):
        for value in (-1, 21, float("nan"), None):
            analysis = deepcopy(self.analysis)
            row = analysis["candidate_windows"]["data"][0]
            if value is None:
                del row["second"]
            else:
                row["second"] = value
            with self.assertRaises(ValueError):
                compare(analysis, self.labels)

    def test_identity_and_event_bounds(self):
        other = deepcopy(self.analysis)
        other["source_video"]["sha256"] = "b" * 64
        with self.assertRaises(ValueError):
            compare(other, self.labels)
        add_event(self.labels, "bad", 2, 21, "exact_interval")
        with self.assertRaises(ValueError):
            compare(self.analysis, self.labels)
