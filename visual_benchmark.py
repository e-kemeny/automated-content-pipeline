"""Offline CLIP comparison on the frozen 1 FPS recording. No production selection."""
import argparse
from collections import defaultdict
import ctypes
import gc
import hashlib
from importlib.metadata import distributions
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
from time import perf_counter

from gpu_runtime_check import memory
from semantic_clip import (MODEL_ID, MODEL_REVISION, PROMPTS, classify_logits,
                           sample_timestamps, validate_timeline)
from transcription import media_sha256, probe_media
from transcription_benchmark import metrics, save

CACHE = Path("output/clip_model_cache/models--openai--clip-vit-base-patch32/snapshots") / MODEL_REVISION
WEIGHTS = "a63082132ba4f97a80bea76823f544493bffa8082296d62d71581a4feff1576f"
PRIMARY = ("cpu_float32", "cuda_float32", "cuda_float16")
BATCHES = (1, 4, 8, 16)


def throughput(reference, seconds, frames):
    values = metrics(reference, seconds, frames)
    return dict(fps=values["audio_seconds_per_second"], speedup=values["speedup"],
                reduction_percent=values["reduction_percent"],
                throughput_gain_percent=100 * (values["speedup"] - 1))


def observations(times, logits):
    if not times or times != sorted(set(times)) or len(times) != len(logits):
        raise ValueError("Expected one result per ordered, distinct timestamp")
    return [classify_logits(t, scores) for t, scores in zip(times, logits)]


def compare(ref, actual):
    if not ref or [r["timestamp"] for r in ref] != [r["timestamp"] for r in actual]:
        raise ValueError("Mismatched frames")
    changed, errors = [], []
    top3 = 0
    shared = 0
    for a, b in zip(ref, actual):
        winners, margins = [], []
        for row in (a, b):
            scores = {p: row["scores"][p]["similarity"] for p in PROMPTS}
            if not all(math.isfinite(x) for x in scores.values()):
                raise ValueError("Nonfinite logits")
            labels = sorted(scores, key=scores.get, reverse=True)
            winners.append(labels[:3])
            margins.append(scores[labels[0]] - scores[labels[1]])
        if winners[0][0] != winners[1][0]:
            changed.append(dict(timestamp=a["timestamp"], reference=winners[0][0],
                                actual=winners[1][0], logit_margins=margins))
        overlap = len(set(winners[0]) & set(winners[1]))
        shared += overlap
        top3 += overlap == 3
        errors.extend(abs(a["scores"][p]["similarity"] - b["scores"][p]["similarity"]) for p in PROMPTS)
    return dict(top1=len(ref)-len(changed), top3_set=top3, frames=len(ref), changes=changed,
                top3_overlap=shared/(3*len(ref)), max_logit_error=max(errors),
                mean_logit_error=statistics.mean(errors))


def embedding_stats(a, b):
    import torch
    x, y = a.double(), b.double()
    delta = (x-y).abs()
    cosine = torch.nn.functional.cosine_similarity(x, y)
    return dict(max_abs=delta.max().item(), mean_abs=delta.mean().item(),
                min_cosine=cosine.min().item(), mean_cosine=cosine.mean().item())


def check(tensor, device, dtype):
    if tensor.device != device or tensor.dtype != dtype:
        raise RuntimeError(f"Expected {device}/{dtype}, received {tensor.device}/{tensor.dtype}")
    return tensor


def batches(count, size):
    if type(size) is not int or size not in BATCHES or count < 1:
        raise ValueError("Unsupported batch size or empty input")
    return [slice(i, min(i+size, count)) for i in range(0, count, size)]


def prepare(report):
    from PIL import Image
    from transformers import CLIPProcessor
    import torch

    source = probe_media("videos/my_recording.mp4")
    prior = json.loads(Path("output/clip_semantic_timeline.json").read_text("utf8"))
    times = sample_timestamps(source["duration_seconds"])
    if (source["sha256"] != prior["video_sha256"] or prior["model_revision"] != MODEL_REVISION
            or prior["model_id"] != MODEL_ID or prior["prompts"] != PROMPTS
            or prior["sampling_filter"] != "fps=1:start_time=0:round=up"
            or times != [r["timestamp"] for r in prior["rows"]]):
        raise ValueError("Incompatible frozen timeline")
    files = {p.name: media_sha256(p) for p in CACHE.iterdir() if p.is_file()}
    if files["pytorch_model.bin"] != WEIGHTS:
        raise ValueError("Unexpected weights")
    report.update(source=source, times=times, model=MODEL_ID, revision=MODEL_REVISION,
                  snapshot_sha256=files, prompts=PROMPTS, sampling_filter=prior["sampling_filter"])
    start = perf_counter()
    processor = CLIPProcessor.from_pretrained(str(CACHE), local_files_only=True, use_fast=False)
    tokens = processor(text=list(PROMPTS.values()), padding=True, return_tensors="pt")
    costs = dict(processor_and_tokens=perf_counter()-start, png_decode=0., preprocess=0.)
    frames, hashes = [], []
    for i in range(len(times)):
        start = perf_counter()
        with Image.open(Path("output/clip_frames") / f"{i+1:06d}.png") as raw:
            rgb = raw.convert("RGB")
        costs["png_decode"] += perf_counter()-start
        hashes.append(hashlib.sha256(rgb.tobytes()).hexdigest())
        start = perf_counter()
        frames.append(processor(images=rgb, return_tensors="pt").pixel_values)
        costs["preprocess"] += perf_counter()-start
    start = perf_counter()
    pixels = torch.cat(frames)
    costs["preprocess"] += perf_counter()-start
    report.update(shared_seconds=costs, rgb_sha256=hashes,
                  processor=processor.image_processor.to_dict())
    # Authenticate cached RGB ordering against source decode outside the measured stage.
    command = ["ffmpeg", "-v", "error", "-nostdin", "-i", source["path"], "-vf",
               prior["sampling_filter"], "-frames:v", str(len(times)), "-pix_fmt", "rgb24",
               "-f", "rawvideo", "pipe:1"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        for digest in hashes:
            frame = proc.stdout.read(source["width"]*source["height"]*3)
            if hashlib.sha256(frame).hexdigest() != digest:
                raise ValueError("Cached frame differs from source grid")
        if proc.wait() != 0:
            raise RuntimeError("Frame verification failed")
    report["source_grid_verified"] = True
    return pixels, tokens


def measure(model, pixels, tokens, times, size, device, dtype, gate=False):
    import torch
    from transformers.models.clip.modeling_clip import _get_vector_norm

    cuda = device.type == "cuda"
    costs = defaultdict(float)

    def timed(key, operation):
        if cuda:
            torch.cuda.synchronize()
        start = perf_counter()
        value = operation()
        if cuda:
            torch.cuda.synchronize()
        costs[key] += perf_counter()-start
        return value

    def normalized(x):
        return x / _get_vector_norm(x)

    inputs = timed("transfer", lambda: {k: v.to(device) for k, v in tokens.items()})
    for key, value in inputs.items():
        check(value, device, tokens[key].dtype)
    text = timed("text", lambda: normalized(model.get_text_features(**inputs)))
    check(text, device, dtype)
    if tuple(text.shape) != (len(PROMPTS), 512):
        raise ValueError("Unexpected text dimensions")
    images, rows, samples = [], [], []
    for part in batches(len(times), size):
        x = timed("transfer", lambda: pixels[part].to(device=device, dtype=dtype))
        check(x, device, dtype)
        image = timed("image", lambda: normalized(model.get_image_features(pixel_values=x)))
        check(image, device, dtype)
        if tuple(image.shape) != (len(times[part]), 512):
            raise ValueError("Unexpected image dimensions")
        logits = timed("similarity", lambda: ((text @ image.T) * model.logit_scale.exp()).T)
        check(logits, device, dtype)
        if gate:
            direct = model(**inputs, pixel_values=x).logits_per_image
            torch.testing.assert_close(logits, direct, rtol=0, atol=0)
        rows.extend(timed("materialize", lambda: observations(times[part], logits.cpu().tolist())))
        images.append(image)
        if cuda:
            free, total = torch.cuda.mem_get_info()
            samples.append(total-free)
    features = torch.cat(images).cpu(), text.cpu()
    if not all(torch.isfinite(v).all() and (v.norm(dim=1) > 0).all() for v in features):
        raise ValueError("Invalid embeddings")
    if [r["timestamp"] for r in rows] != times:
        raise ValueError("Output grid mismatch")
    return dict(seconds=dict(costs), sampled_device_peak=max(samples, default=None)), rows, features


def stats(values):
    return dict(median=statistics.median(values), minimum=min(values), maximum=max(values))


def execute(name, size, report, folder, pixels, tokens, refs, gate=False):
    import torch
    from transformers import CLIPModel

    backend, precision = name.split("_")
    cuda = backend == "cuda"
    device = torch.device("cuda:0" if cuda else "cpu")
    dtype = getattr(torch, precision)
    times = report["times"]
    key = f"{name}_b{size}"
    record = dict(verified=False, device=str(device), dtype=precision, batch=size)
    report["gates" if gate else "runs"][key] = record

    def snapshot():
        return memory(torch.cuda, device) if cuda else None

    record["before"] = snapshot()
    if cuda:
        if record["before"]["device_free"] < 3 * 1024**3:
            raise RuntimeError("Insufficient free VRAM for conservative test")
        torch.cuda.synchronize()
    start = perf_counter()
    model = CLIPModel.from_pretrained(str(CACHE), local_files_only=True, use_safetensors=False)
    model.to(device=device, dtype=dtype).eval()
    if cuda:
        torch.cuda.synchronize()
    init = record["init_seconds"] = perf_counter()-start
    record["loaded"] = snapshot()
    for p in model.parameters():
        check(p, device, dtype)
    n = 2 if gate else size
    measure(model, pixels[:n], tokens, times[:n], size, device, dtype, gate)
    if gate:
        record.update(verified=True, frames=n, direct_logits_equal=True)
        return

    if cuda:
        torch.cuda.reset_peak_memory_stats()
    runs = record["trials"] = []
    for i in range(3):
        trial, rows, features = measure(model, pixels, tokens, times, size, device, dtype)
        validate_timeline(rows, report["source"]["duration_seconds"])
        trial["stage"] = sum(report["shared_seconds"].values()) + init + sum(trial["seconds"].values())
        runs.append(trial)
        if i == 0:
            first = rows
            refs[key] = rows, features
            save(folder / (key+".json"), dict(rows=rows, model_id=MODEL_ID, model_revision=MODEL_REVISION,
                                               prompts=PROMPTS, video_sha256=report["source"]["sha256"]))
        else:
            trial["identical_rows"] = first == rows
        print(key, i+1, trial["seconds"]["image"], trial["stage"], flush=True)
    record["after_trials"] = snapshot()
    record["stage"] = stats([t["stage"] for t in runs])
    record["components"] = {k: stats([t["seconds"][k] for t in runs]) for k in runs[0]["seconds"]}
    record["verified"] = True


def summarize(report, refs):
    for key, (rows, features) in refs.items():
        record = report["runs"][key]
        for baseline in (["cpu_float32_b1"] if key.endswith("_b1") else ["cpu_float32_b1", "cuda_float16_b1"]):
            base = report["runs"][baseline]
            reference, embeddings = refs[baseline]
            record[baseline] = dict(
                image=throughput(base["components"]["image"]["median"],
                                 record["components"]["image"]["median"], len(rows)),
                stage=throughput(base["stage"]["median"], record["stage"]["median"], len(rows)),
                agreement=compare(reference, rows),
                image_embedding=embedding_stats(embeddings[0], features[0]),
                text_embedding=embedding_stats(embeddings[1], features[1]))


def experiment(report, folder):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    torch.set_num_threads(4)
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    power = (ctypes.c_ubyte * 12)()
    report.update(packages={d.name: d.version for d in distributions()}, python=platform.python_version(),
                  ac=power[0] if ctypes.windll.kernel32.GetSystemPowerStatus(power) else None,
                  gpu=torch.cuda.get_device_name(0), cuda=torch.version.cuda, threads=torch.get_num_threads(),
                  smi=subprocess.check_output(["nvidia-smi"], text=True, timeout=10),
                  precision=torch.get_float32_matmul_precision(), tf32=torch.backends.cuda.matmul.allow_tf32,
                  cudnn_tf32=torch.backends.cudnn.allow_tf32, gates={}, runs={},
                  limitations="One recording. Relative prompt agreement only. Device samples at batch ends.")
    refs = {}
    with torch.inference_mode():
        pixels, tokens = prepare(report)
        for gate, names, sizes in [(True, PRIMARY[1:], (1,)), (False, PRIMARY, (1,)),
                                   (False, ("cuda_float16",), BATCHES[1:])]:
            for name in names:
                for size in sizes:
                    execute(name, size, report, folder, pixels, tokens, refs, gate)
                    gc.collect()
                    torch.cuda.empty_cache()
                    if name.startswith("cuda"):
                        group = report["gates" if gate else "runs"]
                        group[f"{name}_b{size}"]["cleanup"] = memory(torch.cuda, "cuda:0")
    summarize(report, refs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("output/visual_benchmark_10h2d.json"))
    path = parser.parse_args().output
    if path.exists() or path.suffix != ".json":
        parser.error("Choose an unused JSON report")
    folder = path.with_suffix("")
    folder.mkdir()
    report = dict(status="failed")
    try:
        experiment(report, folder)
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(path, report)


if __name__ == "__main__":
    main()
