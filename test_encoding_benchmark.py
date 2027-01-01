"""No physical device, FFmpeg or media required."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import encoding_benchmark as b


class EncodingTests(unittest.TestCase):
    def test_unknown_encoder(self):
        with self.assertRaises(ValueError):
            b.encoder("auto")

    def test_portrait_command(self):
        args = b.command("p4", dict(start=30, duration=15), True, Path("clip.mp4"))
        self.assertEqual(args[args.index("-vf")+1], b.VERTICAL_FILTER)
        self.assertEqual(args[args.index("-c:v")+1], "h264_nvenc")
        self.assertNotIn("-hwaccel", args)
        self.assertIn("-n", args)
        self.assertIn("+faststart", args)
        self.assertNotIn("libx264", args)

    def test_landscape_command(self):
        args = b.command("x264", dict(start=25, duration=74), False, Path("part.mkv"))
        self.assertEqual(args[args.index("-c:v"):args.index("-pix_fmt")],
                         ["-c:v", "libx264", "-preset", "fast", "-crf", "18"])
        self.assertIn("pcm_s16le", args)
        self.assertNotIn("-vf", args)

    @patch("encoding_benchmark.subprocess.run")
    def test_no_fallback(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "", "encoder : Lavc63 libx264")
        with self.assertRaises(RuntimeError):
            b.run_ff(["ffmpeg"], [], "h264_nvenc")
        run.assert_called_once()

    @patch("encoding_benchmark.subprocess.run")
    def test_capture_failure(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, "", "No device")
        log = []
        with self.assertRaisesRegex(RuntimeError, "No device"):
            b.run_ff(["ffmpeg"], log, "h264_nvenc")
        self.assertEqual(log[0]["exit"], 1)
        self.assertEqual(log[0]["diagnostics"], "No device")

    def test_timing_size_bitrate(self):
        rows = [dict(seconds=t, size=1500, video_bps=900, frames=600, duration=10)
                for t in (3, 1, 2)]
        result = b.summary(rows, dict(seconds=4, bytes=1000, video_bps=1000))
        self.assertEqual(result["speedup"], 2)
        self.assertEqual(result["fps"], 300)
        self.assertEqual(result["realtime"], 5)
        self.assertEqual(result["reduction"], 50)
        self.assertEqual(result["size_change"], 50)
        self.assertAlmostEqual(result["bitrate_change"], -10)

    def test_presentation_order(self):
        self.assertLess(b.verify_grid([0, .017, .033], 3, 60, .002), .001)
        for pts in ([0], [0, 0, .033], [0, .017, .05], [0, float("nan"), .033]):
            with self.assertRaises(ValueError):
                b.verify_grid(pts, 3, 60, .002)

    def test_quality_parsing(self):
        output = "SSIM Y:0.99 All:0.98 PSNR average:40.1 VMAF score: 95.1"
        self.assertEqual(b.parse_quality(output, True),
                         dict(ssim=.98, psnr_db=40.1, vmaf=95.1))
        with self.assertRaises(ValueError):
            b.parse_quality(output.split("VMAF")[0], True)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(b, "Path", return_value=Path(tmp)):
                folder = b.destination("encoding_benchmark_test")
                with self.assertRaises(FileExistsError):
                    b.destination(folder.name)
        for name in ("../file", "shorts", "encoding_benchmark_x/../y"):
            with self.assertRaises(ValueError):
                b.destination(name)
