"""Experimental device recommendations only. Never run a workload."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from environment_check import package_status, TRANSCRIPTION, LANGUAGE
from gpu_check import inspect_gpu

REQUIRED = dict(transcription=TRANSCRIPTION, visual=LANGUAGE + ("Pillow",),
                language=LANGUAGE, encoding=())
PREFERENCES = ("auto", "cpu", "cuda")


def query(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, check=True)
    return result.stdout


def encoders():
    path = shutil.which("ffmpeg")
    if not path:
        return dict(path=None, error="FFmpeg missing from PATH", hardware=None, h264_nvenc=None)
    try:
        output = query([path, "-hide_banner", "-encoders"])
        names = sorted(set(re.findall(r"(?m)^\s*V[A-Z.]{5}\s+([\w-]+)\s+", output)))
        if "Encoders:" not in output or not names:
            raise ValueError("Invalid encoder list")
        hardware = [n for n in names if n.endswith(("_nvenc", "_amf", "_qsv", "_vaapi",
                                                    "_videotoolbox", "_v4l2m2m", "_mf", "_vulkan"))]
        return dict(path=path, hardware=hardware, h264_nvenc="h264_nvenc" in names,
                    libx264="libx264" in names)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(path=path, error=type(exc).__name__, hardware=None, h264_nvenc=None)


def cuda_probe(package, installed):
    if installed[package]["status"] != "AVAILABLE":
        return dict(reported=None, reason=installed[package]["detail"])
    # Device enumeration only. Avoid device properties, tensors and execution tests.
    code = {
        "torch": "import json,torch; print(json.dumps([torch.version.cuda,torch.cuda.is_available()]))",
        "ctranslate2": "import ctranslate2; print(ctranslate2.get_cuda_device_count())",
    }[package]
    try:
        data = json.loads(query([sys.executable, "-B", "-c", code]))
        if package == "ctranslate2":
            if type(data) is int and data >= 0:
                return dict(reported=data > 0, device_count=data)
        elif isinstance(data, list) and len(data) == 2:
            build, available = data
            if type(available) is bool and ((build is None and not available) or
                    isinstance(build, str) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?", build)):
                return dict(reported=available, cuda_build=build)
        raise ValueError("Invalid device query output")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(reported=None, reason=type(exc).__name__)


def select(stage, capability, preference="auto"):
    """Only a trusted future stage-specific check can set verified=True."""
    if preference not in PREFERENCES:
        raise ValueError("Expected auto, cpu or cuda")
    if preference == "cpu":
        return dict(device="cpu", reason="CPU explicitly requested")
    reasons = []
    if not capability["hardware"]:
        reasons.append("Check NVIDIA device visibility and driver with nvidia-smi")
    if capability["missing"]:
        reasons.append("Check prerequisites in this environment: " + ", ".join(capability["missing"]))
    if capability["reported"] is not True:
        reasons.append("Check support in " + capability["backend"])
    if not capability["implemented"]:
        reasons.append(f"No accelerated {stage} adapter in this pipeline")
    if capability["verified"] is not True:
        reasons.append(f"Verify a representative {stage} workload on this device first")
    if not reasons:
        return dict(device="cuda", reason="Stage workload verified")
    if preference == "cuda":
        return dict(device=None, error="; ".join(reasons))
    return dict(device="cpu", reason="; ".join(reasons))


def cpu_name():
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or None


def detect(preference="auto", overrides=None):
    gpu = inspect_gpu()
    ff = encoders()
    packages = {}
    for name in sorted(set().union(*REQUIRED.values())):
        status, detail = package_status(name)
        packages[name] = dict(status=status, detail=detail)
    probes = {k: cuda_probe(k, packages) for k in ("torch", "ctranslate2")}
    stages = {}
    for stage, requirements in REQUIRED.items():
        backend = dict(transcription="ctranslate2", encoding="h264_nvenc").get(stage, "torch")
        missing = [p for p in requirements if packages[p]["status"] != "AVAILABLE"]
        if stage in ("transcription", "encoding") and not ff["path"]:
            missing.append("ffmpeg")
        if stage == "encoding" and not ff.get("libx264"):
            missing.append("libx264 (CPU)")
        cap = dict(backend=backend, hardware=gpu["hardware"] == "DETECTED" and gpu["driver"] == "AVAILABLE",
                   reported=ff["h264_nvenc"] if stage == "encoding" else probes[backend]["reported"],
                   missing=missing, implemented=stage in ("transcription", "visual"), verified=None)
        pref = (overrides or {}).get(stage, preference)
        stages[stage] = dict(cap, preference=pref, selection=select(stage, cap, pref))
    return dict(schema_version=1, os=platform.system(), release=platform.release(),
                architecture=platform.machine(), python=platform.python_version(),
                interpreter=sys.executable, cpu=cpu_name(), logical_cpus=os.cpu_count(),
                nvidia=gpu, packages=packages, cuda_queries=probes, ffmpeg=ff, stages=stages,
                limitations=["No workload verified. CPU is a preference, not a readiness check.",
                             "Driver CUDA, backend visibility and encoder listings are separate claims."])


def transcription_details():
    """Windows wheel diagnostics in a disposable process. No model construction."""
    import ctypes
    from importlib.metadata import distribution, distributions

    info = dict(packages={d.name: d.version for d in distributions()}, libraries={},
                imports={}, compute_types=None, verified=False,
                limitation="DLL loading and enumeration do not exercise model kernels.")
    handles = []
    for package, names in (
        ("torch", ("cudart64_12", "cublasLt64_12", "cublas64_12")),
        ("ctranslate2", ("cudnn64_9",)),
    ):
        for name in names:
            try:
                folder = "torch/lib" if package == "torch" else package
                path = distribution(package).locate_file(f"{folder}/{name}.dll")
                handles.append(ctypes.WinDLL(str(path)))
                info["libraries"][name] = dict(loaded=True, path=str(path))
            except (OSError, ImportError, AttributeError) as exc:
                info["libraries"][name] = dict(loaded=False, error=str(exc))
    for name in ("ctranslate2", "faster_whisper"):
        try:
            module = __import__(name)
            info["imports"][name] = True
            if name == "ctranslate2":
                count = module.get_cuda_device_count()
                info["device_count"] = count
                info["compute_types"] = [
                    sorted(module.get_supported_compute_types("cuda", i)) for i in range(count)
                ]
        except Exception as exc:
            info["imports"].setdefault(name, False)
            info[name + "_error"] = str(exc)
    return info


def probe_transcription():
    code = (f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
            "from hardware_capabilities import transcription_details as probe; "
            "import json; print(json.dumps(probe()))")
    try:
        data = json.loads(query([sys.executable, "-B", "-c", code]))
        if not isinstance(data, dict) or data.get("verified") is not False:
            raise ValueError("Unexpected transcription report")
        return data
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(verified=False, error=type(exc).__name__)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=PREFERENCES, default="auto")
    for stage in REQUIRED:
        parser.add_argument("--"+stage, choices=PREFERENCES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--transcription-details", action="store_true")
    args = parser.parse_args(argv)
    report = detect(args.device, {s: vars(args)[s] for s in REQUIRED if vars(args)[s]})
    if args.transcription_details:
        report["transcription_environment"] = probe_transcription()
    text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    if args.output:
        try:
            with args.output.open("x", encoding="utf8", newline="\n") as out:
                out.write(text+"\n")
        except OSError as exc:
            parser.error(str(exc))
    print(text)
    return int(any("error" in s["selection"] for s in report["stages"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
