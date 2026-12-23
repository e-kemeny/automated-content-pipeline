"""Synthetic protocol tests only. No media or real review data."""
import unittest

from blind_boundaries import manifests, summarize
from source_identity import canonical
from windows import build_candidate_windows


def fixture():
    source = dict(sha256="a"*64, duration_seconds=150)
    rows = []
    for i in range(6):
        t = 20*(i+1)
        original, = build_candidate_windows([dict(second=t)], 150)
        start = original["start"] + (1 if i else 0)
        rows.append(dict(id=f"{source['sha256']}:{t}", second=t, original=original,
                         proposed=dict(start=start, end=t+5, duration=t+5-start),
                         score=.12345, start_decision="private"))
    return dict(schema_version=1, artifact_type="adaptive-boundaries",
                source_video=source, candidates=rows)


class BlindTests(unittest.TestCase):
    def setUp(self):
        self.key, self.form = manifests(fixture(), 1002)

    def test_seed(self):
        self.assertEqual((self.key, self.form), manifests(fixture(), 1002))
        self.assertNotEqual(self.key["pairs"], manifests(fixture(), 17)[0]["pairs"])
        self.assertEqual({p["assignment"]["A"] for p in self.key["pairs"]}, {"fixed", "adaptive"})

    def test_blind(self):
        for text in (b"fixed", b"adaptive", b"second", b"score", b"private", b"seed",
                     b"duration", b"candidate", b"source", b"start", b"end"):
            self.assertNotIn(text, canonical(self.form))
        self.assertEqual(len(self.form["pairs"]), 5)

    def test_empty(self):
        result = summarize(self.key, self.form)
        self.assertEqual(len(result["identical"]), 1)
        self.assertEqual(result["missing"], 5)
        self.assertEqual(result["responses"], 0)
        self.assertIsNone(result["paired"]["setup"]["mean"])
        self.assertEqual(result["duration_delta"], dict(n=5, mean=-1))

    def test_votes_and_pairs(self):
        for pair, row in zip(self.key["pairs"], self.form["pairs"]):
            for s, v in pair["assignment"].items():
                row["clips"][s]["ratings"]["setup"] = 4 if v == "adaptive" else 2
                row["clips"][s]["flags"]["missing_setup"] = v == "fixed"
        for i, vote in enumerate(("adaptive", "fixed", "tie", "uncertain")):
            self.form["pairs"][i]["preference"] = next(
                (s for s, v in self.key["pairs"][i]["assignment"].items() if v == vote), vote)
        result = summarize(self.key, self.form)
        self.assertEqual(result["votes"], dict(fixed=1, adaptive=1, tie=1, uncertain=1))
        self.assertEqual(result["missing"], 1)
        self.assertEqual(result["paired"]["setup"], dict(n=5, mean=2))
        self.assertEqual(result["failures"]["fixed"]["missing_setup"]["positive"], 5)
        self.assertEqual(result["failures"]["adaptive"]["missing_setup"]["mean"], 0)

    def test_invalid(self):
        clip = self.form["pairs"][0]["clips"]["A"]
        for value in (True, 0, 6, 1.5, "3"):
            clip["ratings"]["pacing"] = value
            with self.assertRaises(ValueError):
                summarize(self.key, self.form)
        clip["ratings"]["pacing"] = None
        clip["flags"]["missing_setup"] = 1
        with self.assertRaises(ValueError):
            summarize(self.key, self.form)

    def test_identity(self):
        report = fixture()
        report["source_video"]["sha256"] = "b"*64
        with self.assertRaises(ValueError):
            manifests(report, 1)
        with self.assertRaises(ValueError):
            summarize(self.key, manifests(fixture(), 17)[1])

    def test_partial(self):
        self.form["pairs"][0]["clips"]["A"]["ratings"]["action"] = 5
        self.assertEqual(summarize(self.key, self.form)["paired"]["action"]["n"], 0)
        self.form["pairs"][0]["clips"]["B"]["file"] = "other.mp4"
        with self.assertRaises(ValueError):
            summarize(self.key, self.form)
