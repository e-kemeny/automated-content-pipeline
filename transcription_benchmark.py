"""Offline Windows small.en experiment. No production device policy changes."""
import argparse
from collections import Counter
import ctypes
from dataclasses import asdict
from difflib import SequenceMatcher
import gc
import json
import math
import os
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import sys
import tempfile
import threading
from time import perf_counter

from gpu_runtime_check import speedup
from hardware_capabilities import transcription_details
from transcription import MODEL_ID, extract_audio, media_sha256, probe_media, validate_segments

REVISION = "d1d751a5f8271d482d14ca55d9e2deeebbae577f"
SNAPSHOT = Path("output/transcription_models/models--Systran--faster-whisper-small.en/snapshots") / REVISION
WEIGHTS = "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"
OPTIONS = dict(language="en", task="transcribe", beam_size=5, temperature=0,
               vad_filter=True, word_timestamps=False)
ORDER = ("cuda_float32", "cpu_float32", "cuda_float16")
RATE = 16000


def save(path, value):
    text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
    with path.open("x", encoding="utf8", newline="\n") as out:
        out.write(text + "\n")


def validate(rows, duration):
    if not rows or any(not row["text"].strip() for row in rows):
        raise ValueError("Missing speech output")
    return validate_segments(rows, duration)


def placement(backend, device, precision):
    actual = (backend.device, backend.compute_type)
    if actual != (device, precision) or (device == "cuda" and list(backend.device_index) != [0]):
        raise RuntimeError(f"Expected {device}:0 {precision}, got {actual} {backend.device_index}")
    return dict(device=backend.device, compute_type=backend.compute_type,
                indices=list(backend.device_index))


def metrics(cpu, elapsed, duration):
    if not all(math.isfinite(t) and t > 0 for t in (cpu, elapsed, duration)):
        raise ValueError("Expected positive finite times")
    return dict(speedup=speedup(cpu, elapsed), reduction_percent=100 * (1 - elapsed / cpu),
                rtf=elapsed / duration, audio_seconds_per_second=duration / elapsed)


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j-1] + (x != y)))
        prev = row
    return prev[-1]


def compare(cpu, gpu):
    a, b = [[normalize(r["text"]) for r in rows] for rows in (cpu, gpu)]
    x, y = " ".join(a).split(), " ".join(b).split()
    edits = distance(x, y)
    ca, cb = Counter(a), Counter(b)
    matches = [(i+k, j+k) for i, j, n in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
               for k in range(n) if a[i+k] and ca[a[i+k]] == cb[a[i+k]] == 1]
    shifts = {}
    for edge in ("start", "end"):
        values = [abs(cpu[i][edge] - gpu[j][edge]) for i, j in matches]
        shifts[edge] = dict(median=median(values), maximum=max(values)) if values else None
    return dict(cpu_count=len(a), gpu_count=len(b), normalized_equal=x == y,
                cpu_words=len(x), edits=edits, disagreement=edits / len(x) if x else None,
                matched_indices=matches, absolute_shift_seconds=shifts,
                unmatched_cpu=[r for i, r in enumerate(cpu) if i not in dict(matches)],
                unmatched_gpu=[r for j, r in enumerate(gpu) if j not in dict(matches).values()])


def memory():
    try:
        raw = subprocess.check_output(["nvidia-smi", "-i", "0", "--query-gpu=memory.used",
                                       "--format=csv,noheader,nounits"], timeout=4)
        used = int(raw)
    except (OSError, subprocess.SubprocessError, ValueError):
        used = None
    # PROCESS_MEMORY_COUNTERS: two DWORDs followed by eight SIZE_T fields.
    counters = (ctypes.c_size_t * 10)()
    size = ctypes.sizeof(counters)
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), counters, size)
    return dict(device_mib=used, working_set_bytes=counters[2] if ok else None)


def transcribe(model, audio, duration):
    start = perf_counter()
    generated, info = model.transcribe(audio, **OPTIONS)
    rows = [dict(start=s.start, end=s.end, text=s.text) for s in generated]
    elapsed = perf_counter() - start
    return validate(rows, duration), elapsed, info


def vad_settings(options):
    settings = asdict(options)
    if settings.get("max_speech_duration_s") == math.inf:
        settings["max_speech_duration_s"] = "unbounded"
    return settings


def run_config(name, audio, duration, folder, result):
    from faster_whisper import WhisperModel

    device, precision = name.split("_")
    result["before"] = memory()
    start = perf_counter()
    model = WhisperModel(str(SNAPSHOT.resolve()), device=device, device_index=0,
                         compute_type=precision, cpu_threads=4, num_workers=1,
                         local_files_only=True)
    setup = result["setup_seconds"] = perf_counter() - start
    result["resolved"] = placement(model.model, device, precision)
    result["after_init"] = memory()
    warm, seconds, info = transcribe(model, audio[:30*RATE], 30)
    result.update(warmup=dict(seconds=seconds, segments=len(warm), audio_seconds=30),
                  decoding=asdict(info.transcription_options), vad=vad_settings(info.vad_options),
                  runs=[])
    print(name, "30s warm-up passed", len(warm), flush=True)
    transcripts = []
    for index in range(3):
        samples = []
        stop = threading.Event()

        def sample():
            while not stop.is_set():
                reading = memory()
                if not stop.is_set():
                    samples.append(reading)
                stop.wait(0.4)

        monitor = threading.Thread(target=sample)
        monitor.start()
        try:
            rows, elapsed, info = transcribe(model, audio, duration)
        finally:
            stop.set()
            monitor.join()
        placement(model.model, device, precision)
        path = folder / f"{name}_{index+1}.json"
        save(path, dict(segments=rows, provenance=dict(result["resolved"], options=OPTIONS,
                                                       model_id=MODEL_ID, model_revision=REVISION,
                                                       inference_seconds=elapsed)))
        peaks = {k: max((s[k] for s in samples if s[k] is not None), default=None)
                 for k in ("device_mib", "working_set_bytes")}
        result["runs"].append(dict(seconds=elapsed, segments=len(rows), path=str(path),
                                   samples=len(samples), sampled_peak=peaks))
        transcripts.append(rows)
        print(name, index+1, elapsed, len(rows), flush=True)
    del model
    gc.collect()
    result["after_cleanup"] = memory()
    times = [r["seconds"] for r in result["runs"]]
    result.update(median=median(times), minimum=min(times), maximum=max(times),
                  total_setup_and_three_runs=setup + sum(times),
                  repeats_identical=all(t == transcripts[0] for t in transcripts),
                  verified=True)
    return transcripts


def experiment(report, folder):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    report["nvidia_smi"] = subprocess.check_output(["nvidia-smi"], text=True, timeout=10)
    cap = re.search(r"\d+W\s*/\s*(\d+)W", report["nvidia_smi"])
    power = (ctypes.c_ubyte * 12)()
    ac = power[0] if ctypes.windll.kernel32.GetSystemPowerStatus(power) else None
    report.update(power_cap_w=int(cap[1]) if cap else None, ac_line_status=ac,
                  python=sys.version, interpreter=sys.executable, os=platform.platform(),
                  threads=4, workers=1, options=OPTIONS, order=ORDER, results={},
                  limitations="Device-wide sampled VRAM, process working set. No GPU process attribution or human labels.")
    env = report["environment"] = transcription_details()
    if not env.get("compute_types") or not {"float32", "float16"} <= set(env["compute_types"][0]):
        raise RuntimeError("CUDA device 0 missing required compute types")
    if not all(item["loaded"] for item in env["libraries"].values()):
        raise RuntimeError("Required DLL load failed")
    handles = [ctypes.WinDLL(item["path"]) for item in env["libraries"].values()]
    from faster_whisper.audio import decode_audio

    source = report["source"] = probe_media("videos/my_recording.mp4")
    prior = json.loads(Path("output/shared_analysis_v1.json").read_text("utf8"))["transcript"]["provenance"]
    if (source["sha256"], MODEL_ID, REVISION) != (prior["source_sha256"], prior["model_id"], prior["model_revision"]):
        raise ValueError("Source or snapshot identity mismatch")
    files = {n: media_sha256(SNAPSHOT / n) for n in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")}
    if files["model.bin"] != WEIGHTS:
        raise ValueError("Unexpected local weights")
    report["model"] = dict(id=MODEL_ID, revision=REVISION, sha256=files)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wav = Path(tmp) / "audio.wav"
        start = perf_counter()
        extract_audio(source["path"], wav)
        audio = decode_audio(str(wav), sampling_rate=RATE)
        prep = perf_counter() - start
        duration = len(audio) / RATE
        report["audio"] = dict(seconds=duration, prep_seconds=prep, rate=RATE, wav_sha256=media_sha256(wav))
    transcripts = {}
    for name in ORDER:
        result = report["results"][name] = dict(verified=False)
        transcripts[name] = run_config(name, audio, source["duration_seconds"], folder, result)
        result["first_stage_seconds"] = prep + result["setup_seconds"] + result["runs"][0]["seconds"]
        result["total_with_shared_prep"] = prep + result["total_setup_and_three_runs"]
    cpu = report["results"]["cpu_float32"]
    for name, result in report["results"].items():
        result["inference"] = metrics(cpu["median"], result["median"], duration)
        if name.startswith("cuda"):
            result["agreement"] = [compare(transcripts["cpu_float32"][0], t) for t in transcripts[name]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("output/transcription_benchmark_10h2c2.json"))
    path = parser.parse_args().output
    if path.exists() or path.suffix != ".json":
        parser.error("Choose an unused .json report path")
    folder = path.with_name(path.stem + "_runs")
    folder.mkdir()
    report = {"status": "failed"}
    try:
        experiment(report, folder)
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(path, report)


if __name__ == "__main__":
    raise SystemExit(main())
