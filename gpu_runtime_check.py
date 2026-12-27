"""Optional PyTorch CUDA detection and tiny arithmetic verification; no models."""
import argparse
import importlib
import json
from pathlib import Path
import platform
import statistics
import time
import re
import sys


def cuda_device(value):
    if not re.fullmatch(r"cuda:[0-9]+", value):
        raise argparse.ArgumentTypeError("device must be cuda:<nonnegative index>")
    return value


SIZES = (256, 512, 1024, 2048)
WARMUPS, REPEATS = 2, 7
ATOL, RTOL = 1e-4, 1e-4


def timing(operation, sync=None):
    samples = []
    for i in range(WARMUPS + REPEATS):
        if sync:
            sync()
        start = time.perf_counter_ns()
        value = operation()
        if sync:
            sync()
        elapsed = time.perf_counter_ns() - start
        del value
        if i >= WARMUPS:
            samples.append(elapsed / 1e6)
    return statistics.median(samples)


def speedup(cpu, gpu):
    return cpu / gpu if cpu > 0 and gpu > 0 else None


def compare(reference, actual):
    if actual.shape != reference.shape or actual.dtype != reference.dtype:
        raise ValueError("Unexpected result shape or dtype")
    if not reference.isfinite().all() or not actual.isfinite().all():
        raise ValueError("Non-finite CPU or GPU result")
    error = (actual-reference).abs()
    return dict(max_abs=error.max().item(), mean_abs=error.double().mean().item(),
                passed=bool((error <= ATOL + RTOL*reference.abs()).all()))


def placed(tensor, device):
    if str(tensor.device) != device:
        raise RuntimeError(f"Expected {device}, received {tensor.device}")
    return tensor


def workload(torch, device, size, row):
    def sync():
        torch.cuda.synchronize(device)

    def check(name, reference, value):
        placed(value, device)
        sync()
        actual = placed(value.cpu(), "cpu")
        result = compare(placed(reference, "cpu"), actual)
        row["checks"][name] = result
        if not result["passed"]:
            raise ValueError(f"{name} outside FP32 tolerance")

    gen = torch.Generator(device="cpu").manual_seed(size)
    a, b = [torch.rand(size, size, generator=gen, dtype=torch.float32, device="cpu") - 0.5
            for _ in range(2)]
    x, y = placed(a.to(device), device), placed(b.to(device), device)
    check("input_a", a, x)
    check("input_b", b, y)
    check("add", a+b, x+y)
    check("multiply", a*b, x*y)
    check("row_sum", a.sum(dim=1), x.sum(dim=1))
    check("mean", b.mean(), y.mean())
    output = placed(x @ y, device)
    check("matmul", a @ b, output)

    def upload():
        return placed(a.to(device), device), placed(b.to(device), device)

    def round_trip():
        left, right = upload()
        return placed(placed(left @ right, device).cpu(), "cpu")

    cpu = timing(lambda: a @ b)
    gpu = timing(lambda: placed(x @ y, device), sync)
    h2d = timing(upload, sync)
    d2h = timing(lambda: placed(output.cpu(), "cpu"), sync)
    inclusive = timing(round_trip, sync)
    row.update(median_ms=dict(cpu=cpu, gpu=gpu, h2d=h2d, d2h=d2h, inclusive=inclusive),
               compute_speedup=speedup(cpu, gpu), inclusive_speedup=speedup(cpu, inclusive))


def memory(cuda, device):
    free, total = cuda.mem_get_info(device)
    return dict(device_free=free, device_total=total,
                allocated=cuda.memory_allocated(device), reserved=cuda.memory_reserved(device),
                peak_allocated=cuda.max_memory_allocated(device),
                peak_reserved=cuda.max_memory_reserved(device))


def verify(device):
    from gpu_check import inspect_gpu
    from hardware_capabilities import REQUIRED, cpu_name
    report = dict(schema_version=1, status="failed", device=device, python=platform.python_version(),
                  interpreter=sys.executable, os=platform.platform(), cpu=cpu_name(),
                  stage_verification=dict.fromkeys(REQUIRED, "unverified"), workloads=[],
                  config=dict(dtype="float32", atol=ATOL, rtol=RTOL, sizes=SIZES, warmups=WARMUPS,
                              repeats=REPEATS, seed="CPU generator seeded by size, uniform [-0.5,0.5)",
                              timing="median wall ms, CUDA synchronized before and after, allocations included"),
                  limitations=["Synthetic PyTorch only. No stage verification or device policy changes.",
                               "Allocator bytes exclude driver and non-PyTorch allocations."])
    stage = "import torch in the isolated environment"
    try:
        torch = importlib.import_module("torch")
        cuda = torch.cuda
        report.update(torch=torch.__version__, cuda_build=torch.version.cuda, nvidia=inspect_gpu())
        stage = "check CUDA wheel, driver and requested device"
        index = int(device.split(":")[1])
        if not torch.version.cuda or not cuda.is_available() or index >= cuda.device_count():
            raise RuntimeError("CUDA unavailable or invalid index, no CPU fallback")
        major, minor = cuda.get_device_capability(index)
        arch = cuda.get_arch_list()
        report.update(gpu=cuda.get_device_name(index), capability=[major, minor], compiled=arch)
        if not any(f"sm_{major}{m}" in arch for m in range(minor+1)):
            raise RuntimeError("No compatible compiled SM found. Check wheel architecture support")
        stage = "configure IEEE FP32"
        torch.set_num_threads(4)
        torch.set_float32_matmul_precision("highest")
        report.update(cpu_threads=torch.get_num_threads(), interop_threads=torch.get_num_interop_threads(),
                      matmul_precision=torch.get_float32_matmul_precision(),
                      matmul_tf32=torch.backends.cuda.matmul.allow_tf32)
        if report["matmul_tf32"] or report["matmul_precision"] != "highest":
            raise RuntimeError("Could not disable TF32")
        stage = "inspect CUDA memory"
        cuda.reset_peak_memory_stats(device)
        report["before_bytes"] = memory(cuda, device)
        for size in SIZES:
            stage = f"FP32 verification at {size}"
            if cuda.mem_get_info(device)[0] < 512 * 1024**2:
                raise RuntimeError("Less than 512 MiB free. Close other GPU workloads and retry")
            row = dict(size=size, checks={})
            report["workloads"].append(row)
            workload(torch, device, size, row)
        stage = "final synchronization and memory query"
        cuda.synchronize(device)
        report["after_bytes"] = memory(cuda, device)
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = f"{stage}: {type(exc).__name__}: {exc}"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify-report", type=Path, help="run bounded FP32 suite, save a new JSON file")
    modes.add_argument("--check-only", action="store_true",
                        help="query runtime/devices without allocating CUDA tensors")
    parser.add_argument("--device", type=cuda_device, default="cuda:0")
    args = parser.parse_args(argv)
    if args.verify_report:
        try:
            with args.verify_report.open("x", encoding="utf8", newline="\n") as out:
                report = verify(args.device)
                print(json.dumps(report, indent=2, allow_nan=False), file=out)
        except OSError as exc:
            parser.error(str(exc))
        print("PyTorch CUDA verification", report["status"], report.get("error", ""))
        return 0 if report["status"] == "passed" else 3
    print(f"Python: {platform.python_version()} | {sys.executable}")
    print("Actual GPU inference: UNVERIFIED (no models are run)")
    print("GPU execution: UNVERIFIED until the arithmetic check passes")
    try:
        torch = importlib.import_module("torch")
    except ModuleNotFoundError as exc:
        if exc.name == "torch":
            print("UNAVAILABLE: PyTorch is not installed in this interpreter")
            return 1
        print(f"ERROR: PyTorch dependency import failed: {exc}")
        return 3
    except Exception as exc:
        print(f"ERROR: PyTorch import failed: {exc}")
        return 3

    stage = "runtime/device detection"
    try:
        print(f"PyTorch: {torch.__version__}")
        print(f"torch.version.cuda: {torch.version.cuda} (build version, not compatibility proof)")
        available = torch.cuda.is_available()
        print(f"torch.cuda.is_available(): {available}")
        if torch.version.cuda is None or not available:
            print("UNAVAILABLE: CPU-only PyTorch or CUDA unavailable; no CPU fallback")
            return 1
        count = torch.cuda.device_count()
        print(f"Detected CUDA devices: {count}")
        for index in range(count):
            print(f"cuda:{index}: {torch.cuda.get_device_name(index)}")
        index = int(args.device.split(":")[1])
        if index >= count:
            print(f"INVALID DEVICE: {args.device}; available indices: 0..{count - 1}")
            return 2
        device = f"cuda:{index}"
        print(f"Selected device: {device}")
        if args.check_only:
            print("DETECTED: selected CUDA device; GPU execution UNVERIFIED (check-only)")
            return 0

        # Small exact integers avoid tolerance decisions; expected values use Python.
        left, right = [1, -2, 3, 0], [4, 5, -6, 7]
        expected = [a + b for a, b in zip(left, right)]
        stage = "tensor allocation/arithmetic"
        a = torch.tensor(left, dtype=torch.int64, device=device)
        b = torch.tensor(right, dtype=torch.int64, device=device)
        result = a + b
        if any(str(tensor.device) != device for tensor in (a, b, result)):
            raise RuntimeError("tensor was not on the requested CUDA device")
        stage = "CUDA synchronization"
        torch.cuda.synchronize(device)
        stage = "CPU transfer/comparison"
        actual = result.cpu().tolist()
        if actual != expected:
            raise RuntimeError(f"arithmetic mismatch: expected {expected}, received {actual}")
        print("PASS: tiny CUDA arithmetic, synchronization and CPU comparison")
        return 0
    except Exception as exc:
        print(f"ERROR: {stage} failed ({type(exc).__name__}): {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
