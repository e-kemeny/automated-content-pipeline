"""CPU-only test doubles for the opt-in verification path."""
import math
import unittest
from unittest.mock import MagicMock, patch

import gpu_runtime_check as check
import hardware_capabilities
from test_gpu_runtime_check import backend


class Scalar(float):
    shape = ()
    dtype = "float32"

    def isfinite(self):
        return self

    def all(self):
        return math.isfinite(self)

    def __sub__(self, other):
        return Scalar(float(self)-other)

    def __le__(self, other):
        return MagicMock(all=lambda: float(self) <= other)

    def abs(self):
        return Scalar(abs(self))

    def item(self):
        return float(self)

    def identity(self):
        return self

    max = double = mean = identity


class SuiteTests(unittest.TestCase):
    def test_tolerance(self):
        self.assertTrue(check.compare(Scalar(0), Scalar(.00009))["passed"])
        self.assertTrue(check.compare(Scalar(100), Scalar(100.005))["passed"])
        result = check.compare(Scalar(0), Scalar(.5))
        self.assertEqual(result, dict(max_abs=.5, mean_abs=.5, passed=False))

    def test_nonfinite(self):
        for value in (math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                check.compare(Scalar(value), Scalar(0))
            with self.assertRaises(ValueError):
                check.compare(Scalar(0), Scalar(value))

    def test_timing(self):
        sync = MagicMock()
        times = [t for ms in (99, 99, 7, 6, 1, 2, 5, 4, 3) for t in (0, ms*1000000)]
        with patch.object(check.time, "perf_counter_ns", side_effect=times):
            self.assertEqual(check.timing(lambda: None, sync), 4)
        self.assertEqual(sync.call_count, 18)
        self.assertEqual(check.speedup(4, 8), .5)
        self.assertIsNone(check.speedup(1, 0))

    def setUp(self):
        self.enterContext(patch.object(hardware_capabilities, "cpu_name", return_value="fixture"))
        self.enterContext(patch("gpu_check.inspect_gpu", return_value={}))
        self.enterContext(patch.object(check.platform, "platform", return_value="fixture"))
        self.enterContext(patch.object(check, "memory", return_value={}))
        self.work = self.enterContext(patch.object(check, "workload"))
        self.torch = backend()[0]
        self.load = self.enterContext(patch.object(check.importlib, "import_module", return_value=self.torch))
        self.torch.cuda.get_device_capability.return_value = (8, 9)
        self.torch.cuda.get_arch_list.return_value = ["sm_86"]
        self.torch.get_float32_matmul_precision.return_value = "highest"
        self.torch.backends.cuda.matmul.allow_tf32 = False
        self.torch.cuda.mem_get_info.return_value = (2**30, 2**31)

    def test_unsupported(self):
        self.torch.cuda.get_arch_list.return_value = ["sm_75"]
        self.assertIn("compiled SM", check.verify("cuda:0")["error"])
        self.torch.cuda.is_available.return_value = False
        self.assertIn("unavailable", check.verify("cuda:0")["error"])
        self.load.side_effect = ImportError("torch missing")
        self.assertIn("torch missing", check.verify("cuda:0")["error"])
        self.work.assert_not_called()

    def test_memory_guard(self):
        self.torch.cuda.mem_get_info.return_value = (100, 2**31)
        self.assertIn("512 MiB", check.verify("cuda:0")["error"])
        self.work.assert_not_called()

    def test_workload_failure(self):
        self.work.side_effect = RuntimeError("synchronization failed")
        report = check.verify("cuda:0")
        self.assertEqual(report["status"], "failed")
        self.assertIn("synchronization failed", report["error"])
        self.assertNotIn("compute_speedup", report["workloads"][0])

    def test_scope_and_placement(self):
        with self.assertRaises(RuntimeError):
            check.placed(MagicMock(device="cpu"), "cuda:0")
        report = check.verify("cuda:0")
        self.assertEqual(report["status"], "passed")
        self.assertEqual(set(report["stage_verification"].values()), {"unverified"})
        self.assertEqual(self.work.call_count, 4)
