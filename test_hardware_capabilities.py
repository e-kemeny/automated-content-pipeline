"""No physical hardware or model dependencies."""
import subprocess
import unittest
from unittest.mock import patch

import hardware_capabilities as hw


class HardwareTests(unittest.TestCase):
    def setUp(self):
        self.which = self.enterContext(patch("shutil.which", side_effect=lambda name: name))
        self.packages = self.enterContext(patch.object(hw, "package_status", return_value=("AVAILABLE", "mock")))
        self.run = self.enterContext(patch("subprocess.run", side_effect=self.reply))
        self.xml = ("<nvidia_smi_log><driver_version>600</driver_version><attached_gpus>1</attached_gpus>"
                    "<gpu><product_name>Mock</product_name></gpu></nvidia_smi_log>")
        self.torch = '["12.6",true]'

    def reply(self, args, **kwargs):
        self.assertGreater(kwargs["timeout"], 0)
        self.assertFalse(kwargs.get("shell"))
        if args[0] == "ffmpeg":
            text = "Encoders:\n V..... h264_nvenc NVIDIA\n V..... libx264 software"
        elif args[0] == "nvidia-smi":
            text = self.xml
        else:
            self.assertEqual(args[0], hw.sys.executable)
            text = self.torch if "torch" in args[-1] else "1"
        return subprocess.CompletedProcess(args, 0, text, "")

    def test_cpu_only(self):
        self.xml = "No devices were found"
        self.torch = "[null,false]"
        result = hw.detect()
        self.assertEqual(result["nvidia"]["hardware"], "NOT DETECTED")
        self.assertFalse(result["cuda_queries"]["torch"]["reported"])
        self.assertTrue(all(s["selection"]["device"] == "cpu" for s in result["stages"].values()))

    def test_missing_packages(self):
        self.packages.return_value = ("MISSING", "not installed")
        result = hw.detect("cuda")
        self.assertEqual(result["nvidia"]["hardware"], "DETECTED")
        self.assertIn("ctranslate2", result["stages"]["transcription"]["selection"]["error"])
        self.assertEqual(self.run.call_count, 2)

    def test_advertised_only(self):
        result = hw.detect()
        for stage in result["stages"].values():
            self.assertTrue(stage["reported"])
            self.assertIsNone(stage["verified"])
            self.assertEqual(stage["selection"]["device"], "cpu")
        self.assertTrue(result["ffmpeg"]["h264_nvenc"])
        self.assertFalse(result["stages"]["encoding"]["implemented"])

    def test_independent_selection(self):
        stages = hw.detect(overrides={"encoding": "cuda", "language": "cpu"})["stages"]
        self.assertIsNone(stages["encoding"]["selection"]["device"])
        verified = dict(stages["visual"], verified=True)
        self.assertEqual(hw.select("visual", verified)["device"], "cuda")
        self.assertEqual(hw.select("visual", verified, "cpu")["device"], "cpu")
        self.assertEqual(stages["transcription"]["selection"]["device"], "cpu")

    def test_missing_tools(self):
        self.which.side_effect = None
        self.which.return_value = None
        result = hw.detect()
        self.assertIsNone(result["ffmpeg"]["h264_nvenc"])
        self.assertEqual(result["nvidia"]["hardware"], "UNVERIFIED")

    def test_timeout(self):
        self.run.side_effect = subprocess.TimeoutExpired("mock", 10)
        result = hw.detect()
        self.assertIn("timed out", result["nvidia"]["error"])
        self.assertIsNone(result["ffmpeg"]["hardware"])
        self.assertIsNone(result["cuda_queries"]["torch"]["reported"])

    def test_malformed(self):
        self.run.side_effect = None
        self.run.return_value = subprocess.CompletedProcess([], 0, "garbage", "")
        self.assertTrue(all(s["reported"] is None for s in hw.detect()["stages"].values()))

    @patch("builtins.print")
    def test_cli(self, output):
        self.assertEqual(hw.main(["--visual", "cuda"]), 1)
        self.assertIn("Verify a representative visual workload", output.call_args.args[0])
        self.assertEqual(hw.main(["--device", "cpu"]), 0)


class TranscriptionTests(unittest.TestCase):
    @patch("hardware_capabilities.query", return_value='{"verified": true}')
    def test_reject_operational_claim(self, query):
        self.assertIn("error", hw.probe_transcription())

    @patch("hardware_capabilities.query", side_effect=subprocess.TimeoutExpired("probe", 15))
    def test_probe_timeout(self, query):
        self.assertFalse(hw.probe_transcription()["verified"])

    @patch("importlib.metadata.distributions", return_value=[])
    @patch("importlib.metadata.distribution")
    @patch("ctypes.WinDLL", create=True)
    def test_enumeration_without_models(self, dll, dist, packages):
        from unittest.mock import Mock
        backend = Mock()
        backend.get_cuda_device_count.return_value = 1
        backend.get_supported_compute_types.return_value = {"int8_float16", "float16"}
        with patch.dict("sys.modules", ctranslate2=backend, faster_whisper=Mock()):
            result = hw.transcription_details()
            self.assertEqual(result["compute_types"], [["float16", "int8_float16"]])
            self.assertFalse(result["verified"])
            backend.get_cuda_device_count.return_value = 0
            dll.side_effect = OSError("missing")
            result = hw.transcription_details()
            self.assertEqual(result["compute_types"], [])
            self.assertFalse(result["libraries"]["cublas64_12"]["loaded"])
            backend.get_supported_compute_types.assert_called_once_with("cuda", 0)
