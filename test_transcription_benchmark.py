"""CPU-only regression tests for the offline benchmark."""
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

import transcription_benchmark as b


def row(text, start=0, end=1):
    return dict(start=start, end=end, text=text)


class BenchmarkTests(unittest.TestCase):
    def test_matching_times(self):
        self.assertEqual(b.metrics(10, 2, 20),
                         dict(speedup=5, reduction_percent=80, rtf=.1, audio_seconds_per_second=10))
        for value in (0, -1, float("nan")):
            with self.assertRaises(ValueError):
                b.metrics(10, value, 20)

    def test_normalization_and_edits(self):
        self.assertEqual(b.normalize("  Go, GO!  123"), "go go 123")
        self.assertEqual(b.distance("a b c".split(), "a z".split()), 2)
        self.assertEqual(b.distance([], ["one"]), 1)
        result = b.compare([row("A b")], [row("A c.")])
        self.assertEqual(result["disagreement"], .5)
        self.assertIsNone(result["absolute_shift_seconds"]["start"])

    def test_split_and_shift(self):
        result = b.compare([row("A B"), row("Finish!", 2, 3)],
                           [row("a"), row("b"), row("finish", 2.5, 3)])
        self.assertTrue(result["normalized_equal"])
        self.assertEqual(result["matched_indices"], [(1, 2)])
        self.assertEqual(result["absolute_shift_seconds"]["start"]["median"], .5)

    def test_ambiguous_repetition(self):
        repeated = [row("go"), row("go", 1, 2)]
        self.assertFalse(b.compare(repeated, repeated)["matched_indices"])

    def test_missing_or_invalid_output(self):
        for rows in ([], [row(" ")], [row("a", -1)], [row("a", 0, 4)],
                     [row("x", float("nan"))], [row("a", 1, 2), row("b")]):
            with self.assertRaises(ValueError):
                b.validate(rows, 3)

    def test_placement(self):
        for device, precision, index in (("cpu", "float16", 0), ("cuda", "float32", 0),
                                         ("cuda", "float16", 1)):
            backend = SimpleNamespace(device=device, compute_type=precision, device_index=[index])
            with self.assertRaises(RuntimeError):
                b.placement(backend, "cuda", "float16")

    def test_lazy_failure(self):
        def failed():
            yield SimpleNamespace(**row("ok"))
            raise RuntimeError("kernel failure")
        model = Mock()
        model.transcribe.return_value = failed(), None
        with self.assertRaisesRegex(RuntimeError, "kernel failure"):
            b.transcribe(model, None, 2)

    @patch.dict("sys.modules", {"faster_whisper": Mock()})
    @patch.object(b, "memory", return_value={})
    def test_warmup_alone_never_verifies(self, memory):
        from faster_whisper import WhisperModel
        model = WhisperModel.return_value
        model.model = SimpleNamespace(device="cuda", device_index=[0], compute_type="float16")
        result = dict(verified=False)
        with patch.object(b, "transcribe", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                b.run_config("cuda_float16", [], 60, None, result)
        self.assertFalse(result["verified"])
        self.assertTrue(WhisperModel.call_args.kwargs["local_files_only"])
        self.assertEqual(WhisperModel.call_args.kwargs["device"], "cuda")
        self.assertEqual(WhisperModel.call_args.kwargs["compute_type"], "float16")

    def test_unbounded_vad_limit(self):
        from dataclasses import make_dataclass
        options = make_dataclass("Options", ["max_speech_duration_s"])(float("inf"))
        self.assertEqual(b.vad_settings(options)["max_speech_duration_s"], "unbounded")
        self.assertEqual(options.max_speech_duration_s, float("inf"))
