"""Offline benchmark of the frozen language-v1 prompt. No production activation."""
import argparse
from collections import Counter
import ctypes
import gc
from importlib.metadata import distributions
import json
import math
import os
from pathlib import Path
import platform
from statistics import mean, median
import subprocess
import threading
from time import perf_counter

from gpu_runtime_check import memory, speedup
from language_scoring import (MODEL_ID, MODEL_REVISION, SYSTEM_PROMPT, GENERATION,
                              contract, context_prompt, fingerprint, parse_scores)
from shared_analysis import LANGUAGE_SIGNALS, load_analysis
from transcription import media_sha256
from transcription_benchmark import save
from visual_benchmark import check

CACHE = Path("output/language_model_cache/models--Qwen--Qwen2.5-1.5B-Instruct/snapshots") / MODEL_REVISION
SOURCE = Path("output/shared_analysis_v1.json")
MIB = 1024**2


def feasibility(count, config, width, free):
    length = contract()["max_input_tokens"] + GENERATION["max_new_tokens"]
    head = config["hidden_size"] // config["num_attention_heads"]
    kv = 2 * config["num_hidden_layers"] * config["num_key_value_heads"] * head * length * width
    weights = count * width
    reserve = 1280 * MIB  # Activations, temporary buffers, allocator and runtime margin.
    return dict(weights=weights, max_kv=kv, reserve=reserve, free=free,
                required=weights+kv+reserve, safe=free >= weights+kv+reserve)


def rate(reference, elapsed, tokens):
    if not all(math.isfinite(x) and x > 0 for x in (reference, elapsed, tokens)):
        raise ValueError("Expected positive times and tokens")
    return dict(speedup=speedup(reference, elapsed), reduction_percent=100*(1-elapsed/reference),
                tokens_per_second=tokens/elapsed)


def identity(row):
    return tuple(row[k] for k in ("segment_index", "start", "end", "text"))


def validate_order(segments, rows):
    if not rows or len(rows) != len(segments) or any(
            identity(r) != (i, s["start"], s["end"], s["text"])
            for i, (s, r) in enumerate(zip(segments, rows))):
        raise ValueError("Missing or mismatched segment identity")


def parsed(raw):
    try:
        return dict(scores=parse_scores(raw), failure_reason=None, status="scored")
    except ValueError as exc:
        return dict(scores=None, failure_reason=str(exc), status="invalid_output")


def concentration(rows):
    vectors = Counter(tuple(r["scores"][k] for k in LANGUAGE_SIGNALS)
                      for r in rows if r["scores"] is not None)
    valid = sum(vectors.values())
    return dict(valid=valid, invalid=len(rows)-valid, valid_rate=valid/len(rows) if rows else None,
                unique=len(vectors), most_common=dict(zip(LANGUAGE_SIGNALS, vectors.most_common(1)[0][0]))
                if vectors else None, frequency=max(vectors.values(), default=0))


def compare(ref, rows):
    if not ref or [identity(r) for r in ref] != [identity(r) for r in rows]:
        raise ValueError("Different segment mapping")
    pairs = list(zip(ref, rows))
    valid = [(a, b) for a, b in pairs if a["scores"] and b["scores"]]
    dimensions = {}
    for k in LANGUAGE_SIGNALS:
        errors = [abs(a["scores"][k]-b["scores"][k]) for a, b in valid]
        dimensions[k] = dict(mean_abs=mean(errors) if errors else None,
                             max_abs=max(errors, default=None), exact=errors.count(0))
    return dict(comparable=len(valid), dimensions=dimensions,
                identical_tokens=sum(a["tokens"] == b["tokens"] for a, b in pairs),
                exact_vectors=sum(a["scores"] == b["scores"] for a, b in valid),
                differences=[dict(index=a["segment_index"], cpu=a["scores"], gpu=b["scores"])
                             for a, b in valid if a["scores"] != b["scores"]])


def timed(fn, sync=None):
    if sync:
        sync()
    start = perf_counter()
    result = fn()
    if sync:
        sync()
    return result, perf_counter()-start


def segment(model, tokenizer, segments, i, device, sync):
    import torch

    def prepare():
        prompt = context_prompt(segments, i)
        messages = [dict(role="system", content=SYSTEM_PROMPT), dict(role="user", content=prompt)]
        formatted = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        return tokenizer(formatted, return_tensors="pt")

    inputs, prompt_time = timed(prepare)
    length = inputs.input_ids.shape[-1]
    if length > contract()["max_input_tokens"]:
        raise ValueError("Input too long")
    inputs, transfer = timed(lambda: inputs.to(device), sync)
    for tensor in inputs.values():
        check(tensor, device, torch.long)
    output, generation = timed(lambda: model.generate(
        **inputs, **GENERATION, pad_token_id=tokenizer.eos_token_id), sync)
    check(output, device, torch.long)
    if output.shape[0] != 1 or not torch.equal(output[:, :length], inputs.input_ids):
        raise ValueError("Generated sequence does not match prompt")
    tokens, download = timed(lambda: output[0, length:].cpu().tolist(), sync)
    raw, decode = timed(lambda: tokenizer.decode(tokens, skip_special_tokens=True))
    result, parse = timed(lambda: parsed(raw))
    costs = dict(prompt=prompt_time, transfer=transfer, generation=generation,
                 download=download, decode=decode, parse=parse)
    return dict(**segments[i], segment_index=i, input_tokens=length, tokens=tokens,
                generated_tokens=len(tokens), raw_output=raw, **result, seconds=costs,
                input_device=str(inputs.input_ids.device), output_device=str(output.device),
                latency=sum(costs.values()))


def trial(model, tokenizer, segments, device, sync, path):
    rows = []
    for i in range(len(segments)):
        row = segment(model, tokenizer, segments, i, device, sync)
        rows.append(row)
        if not row["scores"]:
            save(path, rows)
            raise ValueError(f"{path} segment {i}: {row['failure_reason']}")
        if (i+1) % 5 == 0:
            print(path.name, i+1, "segments", flush=True)
    validate_order(segments, rows)
    save(path, rows)
    costs = {k: sum(r["seconds"][k] for r in rows) for k in rows[0]["seconds"]}
    latency = [r["latency"] for r in rows]
    count = sum(r["generated_tokens"] for r in rows)
    return rows, dict(path=str(path), costs=costs, workload=sum(latency),
                      input_tokens=sum(r["input_tokens"] for r in rows), generated_tokens=count,
                      tokens_per_second=count/costs["generation"], concentration=concentration(rows),
                      latency=dict(minimum=min(latency), median=median(latency), maximum=max(latency)))


def run(name, record, report, segments, folder):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    backend, precision = name.split("_")
    cuda = backend == "cuda"
    device = torch.device("cuda:0" if cuda else "cpu")
    dtype = getattr(torch, precision)
    sync = torch.cuda.synchronize if cuda else None
    local = dict(local_files_only=True, trust_remote_code=False)
    if cuda:
        record["before"] = memory(torch.cuda, device)
        if record["before"]["device_free"] < report["estimates"][precision]["required"]:
            raise RuntimeError("Insufficient current GPU memory")
    tokenizer, tok_time = timed(lambda: AutoTokenizer.from_pretrained(str(CACHE), **local))
    model, setup = timed(lambda: AutoModelForCausalLM.from_pretrained(
        str(CACHE), dtype=dtype, use_safetensors=True, **local).to(device).eval(), sync)
    if sum(p.numel() for p in model.parameters()) != report["parameter_count"]:
        raise ValueError("Unexpected parameter count")
    for p in model.parameters():
        check(p, device, dtype)
    for buf in model.buffers():
        if buf.device != device:
            raise RuntimeError("Off-device model buffer")
    record.update(tokenizer_seconds=tok_time, model_seconds=setup, dtype=str(model.dtype),
                  device=str(model.device), attention=model.config._attn_implementation,
                  generation_defaults=model.generation_config.to_dict(), overrides=dict(
                      **GENERATION, pad_token_id=tokenizer.eos_token_id),
                  tokenizer=type(tokenizer).__name__, chat_template=tokenizer.chat_template,
                  tokenizer_options=dict(tokenize=False, add_generation_prompt=True, truncation=False,
                                         padding=False, skip_special_tokens=True))
    if cuda:
        record["loaded"] = memory(torch.cuda, device)
    warm = record["warmup"] = []
    for i in range(2):
        row = segment(model, tokenizer, segments, i, device, sync)
        warm.append(row)
        if not row["scores"]:
            raise ValueError(f"Warm-up {i}: {row['failure_reason']}")
    validate_order(segments[:2], warm)
    print(name, "two-segment gate passed", flush=True)
    samples = []
    stop = threading.Event()

    def sample():
        while not stop.wait(.2):
            free, total = torch.cuda.mem_get_info(0)
            samples.append(total-free)

    if cuda:
        torch.cuda.reset_peak_memory_stats()
        monitor = threading.Thread(target=sample)
        monitor.start()
    trials = record["trials"] = []
    outputs = []
    try:
        for index in range(3 if cuda else 1):
            path = folder / f"{name}_{index+1}.json"
            rows, summary = trial(model, tokenizer, segments, device, sync, path)
            summary["stage"] = setup + tok_time + summary["workload"]
            trials.append(summary)
            outputs.append(rows)
            print(name, index+1, summary["stage"], summary["concentration"], flush=True)
    finally:
        stop.set()
        if cuda:
            monitor.join()
            record.update(sampled_peak=max(samples, default=None), samples=len(samples),
                          after=memory(torch.cuda, device))
    record.update(status="passed", generation_median=median(t["costs"]["generation"] for t in trials),
                  stage_median=median(t["stage"] for t in trials))
    return outputs


def experiment(report, folder):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    torch.set_num_threads(4)
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    data = load_analysis(SOURCE)
    segments = data["transcript"]["data"]
    signature = fingerprint(dict(contract=contract(), transcript=segments))
    if len(segments) != 19 or any(v["provenance"]["input_signature"] != signature
                                  for v in data["language"].values()):
        raise ValueError("Unexpected transcript or scoring contract")
    hashes = {p.name: media_sha256(p) for p in CACHE.iterdir() if p.is_file()}
    if hashes["model.safetensors"] != "dd924a11b4c220f385b51ffa522daea7c9f3d850e31b162bb5661df483c6d3ee":
        raise ValueError("Unexpected model weights")
    with (CACHE / "model.safetensors").open("rb") as handle:
        header = json.loads(handle.read(int.from_bytes(handle.read(8), "little")))
    count = sum(math.prod(t["shape"]) for t in header.values() if "shape" in t)
    config = json.loads((CACHE/"config.json").read_text("utf8"))
    free, total = torch.cuda.mem_get_info()
    power = (ctypes.c_ubyte * 12)()
    report.update(parameter_count=count, snapshot=hashes, contract=contract(), input_signature=signature,
                  analysis_sha256=media_sha256(SOURCE), source=data["source_video"],
                  weight_formats=sorted({t["dtype"] for t in header.values() if "dtype" in t}),
                  packages={d.name: d.version for d in distributions()}, python=platform.python_version(),
                  gpu=torch.cuda.get_device_name(), total=total, free=free, cuda=torch.version.cuda,
                  smi=subprocess.check_output(["nvidia-smi"], text=True, timeout=10),
                  ac=power[0] if ctypes.windll.kernel32.GetSystemPowerStatus(power) else None,
                  matmul=torch.get_float32_matmul_precision(), tf32=torch.backends.cuda.matmul.allow_tf32,
                  cudnn_tf32=torch.backends.cudnn.allow_tf32, threads=torch.get_num_threads(), batch=1,
                  estimates={p: feasibility(count, config, w, free) for p, w in [("float32",4),("float16",2)]},
                  limitations="One edited recording, single CPU trial, no independent semantic labels.",
                  order=["cuda_float16", "cuda_float32", "cpu_float32"], results={})
    if not report["estimates"]["float16"]["safe"]:
        raise RuntimeError("Insufficient GPU memory for FP16")
    outputs = {}
    for name in report["order"]:
        cuda = name.startswith("cuda")
        record = report["results"][name] = {}
        if cuda and not report["estimates"][name.split("_")[1]]["safe"]:
            record.update(status="skipped", reason="Insufficient VRAM budget")
            continue
        try:
            with torch.inference_mode():
                outputs[name] = run(name, record, report, segments, folder)
        except Exception as exc:
            record.update(status="failed", error=f"{type(exc).__name__}: {exc}")
            print(name, record["error"], flush=True)
        gc.collect()
        if cuda:
            torch.cuda.empty_cache()
            record["cleanup"] = memory(torch.cuda, "cuda:0")
    cpu = report["results"]["cpu_float32"]
    if not cpu.get("status") == "passed" or "cuda_float16" not in outputs:
        raise RuntimeError("Incomplete primary comparison")
    for name, trials in outputs.items():
        if name.startswith("cuda"):
            result = report["results"][name]
            for rows, summary in zip(trials, result["trials"]):
                summary["agreement"] = compare(outputs["cpu_float32"][0], rows)
            result.update(generation_speedup=speedup(cpu["generation_median"], result["generation_median"]),
                          stage_speedup=speedup(cpu["stage_median"], result["stage_median"]))
            for t in result["trials"]:
                t["generation_comparison"] = rate(cpu["generation_median"], t["costs"]["generation"],
                                                  t["generated_tokens"])
                t["stage_reduction_percent"] = 100*(1-t["stage"]/cpu["stage_median"])
    report["recommendation"] = "CUDA FP16 for further tests on this device within its VRAM budget only."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("output/language_benchmark_10h2e.json"))
    path = parser.parse_args().output
    if path.exists() or path.suffix != ".json":
        parser.error("Choose a new JSON path")
    folder = path.with_suffix("")
    folder.mkdir()
    report = dict(status="failed")
    try:
        experiment(report, folder)
        report["status"] = "partial" if any(r["status"] == "failed" for r in report["results"].values()) else "passed"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(path, report)


if __name__ == "__main__":
    main()
