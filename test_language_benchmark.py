"""CPU-only tests. No model or optional packages required."""
from types import SimpleNamespace
import unittest

import language_benchmark as b

RAW = '{"relevance":0.9,"humor":0.2,"reaction":0.7,"narrative_context":0.8}'


def row(index, raw=RAW):
    return dict(start=index, end=index + 1, segment_index=index, text=str(index),
                tokens=list(raw), **b.parsed(raw))


class LanguageBenchmarkTests(unittest.TestCase):
    def test_speed(self):
        self.assertEqual(b.rate(10, 2, 100),
                         dict(speedup=5, reduction_percent=80, tokens_per_second=50))
        for value in (0, -1, float("inf")):
            with self.assertRaises(ValueError):
                b.rate(1, value, 10)

    def test_memory(self):
        cfg = dict(hidden_size=1536, num_attention_heads=12,
                   num_key_value_heads=2, num_hidden_layers=28)
        fp32, fp16 = [b.feasibility(1543714304, cfg, width, 7043*b.MIB) for width in (4, 2)]
        self.assertEqual(fp32["weights"], 6174857216)
        self.assertEqual(fp32["max_kv"], 2*28*2*128*4256*4)
        self.assertFalse(fp32["safe"])
        self.assertTrue(fp16["safe"])

    def test_concentration(self):
        rows = [row(0), row(1), row(2, RAW.replace("0.9", "0.5")), row(3, "")]
        dist = b.concentration(rows)
        self.assertEqual((dist["unique"], dist["frequency"], dist["invalid"]), (2, 2, 1))
        self.assertEqual(dist["valid_rate"], .75)

    def test_score_deltas(self):
        cpu = [row(0), row(1)]
        gpu = [row(0), row(1, RAW.replace("0.7", "0.1"))]
        result = b.compare(cpu, gpu)
        self.assertEqual(result["exact_vectors"], 1)
        self.assertEqual(result["dimensions"]["humor"]["exact"], 2)
        self.assertAlmostEqual(result["dimensions"]["reaction"]["mean_abs"], .3)
        self.assertAlmostEqual(result["dimensions"]["reaction"]["max_abs"], .6)

    def test_formatting_only(self):
        result = b.compare([row(0)], [row(0, RAW + "\n")])
        self.assertEqual(result["exact_vectors"], 1)
        self.assertEqual(result["identical_tokens"], 0)

    def test_strict_invalid(self):
        for raw in ("{}", RAW.replace("0.2", "NaN"), RAW.replace("0.2", "2"), RAW + RAW):
            invalid = row(0, raw)
            self.assertIsNone(invalid["scores"])
            self.assertTrue(invalid["failure_reason"])
            result = b.compare([row(0)], [invalid])
            self.assertEqual(result["comparable"], 0)
            self.assertIsNone(result["dimensions"]["humor"]["mean_abs"])

    def test_identity(self):
        expected = [row(0), row(1)]
        b.validate_order(expected, expected)
        for rows in (expected[::-1], expected[:1], [row(0), dict(row(1), start=.5)]):
            with self.assertRaises(ValueError):
                b.validate_order(expected, rows)
            with self.assertRaises(ValueError):
                b.compare(expected, rows)

    def test_no_fallback(self):
        tensor = SimpleNamespace(device="cuda:0", dtype="float16")
        self.assertIs(b.check(tensor, "cuda:0", "float16"), tensor)
        for spec in (("cpu", "float16"), ("cuda:0", "float32")):
            with self.assertRaises(RuntimeError):
                b.check(tensor, *spec)
