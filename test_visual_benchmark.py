"""No GPU or ML dependencies required."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import visual_benchmark as v


class VisualTests(unittest.TestCase):
    def test_timing(self):
        r = v.throughput(10, 2, 100)
        self.assertEqual((r["fps"], r["speedup"], r["reduction_percent"],
                          r["throughput_gain_percent"]), (50, 5, 80, 400))
        self.assertEqual(v.stats([1, 9, 2]), dict(minimum=1, maximum=9, median=2))
        with self.assertRaises(ValueError):
            v.throughput(1, 0, 100)

    def test_batches(self):
        self.assertEqual(v.batches(5, 4), [slice(0, 4), slice(4, 5)])
        for size in (0, -1, True, 2, 32):
            with self.assertRaises(ValueError):
                v.batches(232, size)

    def test_order_and_missing_results(self):
        for times in ([1, 0], [0, 0], [0], []):
            with self.assertRaises(ValueError):
                v.observations(times, [[0]*7]*2)

    def test_nonfinite(self):
        for value in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                v.observations([0], [[value]*7])

    def test_agreement_and_margins(self):
        a = v.observations([0], [[4, 3, 2, 1, 0, 0, 0]])
        b = v.observations([0], [[3, 4, 2, 1, 0, 0, 0]])
        result = v.compare(a, b)
        self.assertEqual(result["top1"], 0)
        self.assertEqual(result["top3_set"], 1)
        self.assertEqual(result["changes"][0]["logit_margins"], [1, 1])
        self.assertEqual(result["max_logit_error"], 1)
        self.assertAlmostEqual(result["mean_logit_error"], 2/7)
        b[0]["timestamp"] = 1
        with self.assertRaises(ValueError):
            v.compare(a, b)

    def test_ties_use_prompt_order(self):
        rows = v.observations([0], [[1]*7])
        self.assertEqual(rows[0]["label"], next(iter(v.PROMPTS)))
        self.assertEqual(v.compare(rows, rows)["top1"], 1)

    def test_no_device_or_precision_fallback(self):
        tensor = SimpleNamespace(device="cuda:0", dtype="float16")
        self.assertIs(v.check(tensor, "cuda:0", "float16"), tensor)
        for placement in (("cpu", "float16"), ("cuda:0", "float32")):
            with self.assertRaises(RuntimeError):
                v.check(tensor, *placement)

    @patch.dict("sys.modules", {"torch": Mock(), "transformers": Mock()})
    def test_failed_gate_does_not_verify_stage(self):
        import torch
        report = dict(times=[0, 1], gates={}, runs={})
        torch.device.return_value.type = "cuda"
        with patch.object(v, "memory", return_value={"device_free": 0}):
            with self.assertRaisesRegex(RuntimeError, "VRAM"):
                v.execute("cuda_float16", 1, report, None, None, None, {}, gate=True)
        self.assertFalse(report["gates"]["cuda_float16_b1"]["verified"])
        self.assertFalse(report["runs"])
