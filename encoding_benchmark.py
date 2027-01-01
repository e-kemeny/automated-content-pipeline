"""Offline Windows H.264 benchmark for the frozen 60 fps export plans."""
import argparse
import ctypes
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import tempfile
import threading
from time import perf_counter

from export_shorts import plan_export, VERTICAL_FILTER, verify_duration, probe_clip
from export_longform import prepare_plan
from gpu_runtime_check import speedup
from hardware_capabilities import encoders
from transcription_benchmark import save

VIDEO = Path("videos/my_recording.mp4")
ANALYSIS = Path("output/shared_analysis_v1.json")
CONFIGS = ("x264", "p4", "p6")
FF = ["ffmpeg", "-hide_banner", "-nostdin", "-n", "-nostats"]
MAP = ["-map", "0:v:0", "-map", "0:a:0"]
FINAL = ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]


def encoder(name):
    if name not in CONFIGS:
        raise ValueError("Unknown configuration")
    if name == "x264":
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "18"]
    return ["-c:v", "h264_nvenc", "-preset", name, "-tune", "hq",
            "-rc", "vbr", "-cq", "19", "-b:v", "0"]


def command(name, row, portrait, path):
    filters = ["-vf", VERTICAL_FILTER] if portrait else []
    tail = FINAL if portrait else ["-fps_mode", "cfr", "-r", "60.0", "-c:a", "pcm_s16le",
                                   "-ar", "48000", "-ac", "2"]
    return (FF + ["-ss", str(row["start"]), "-i", str(VIDEO.resolve()), "-t", str(row["duration"])]
            + MAP + filters + encoder(name) + ["-pix_fmt", "yuv420p"] + tail + [str(path)])


def capture(args):
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def run_ff(cmd, log, expected=None):
    entry = dict(command=cmd)
    log.append(entry)
    start = perf_counter()
    result = subprocess.run(cmd, capture_output=True, text=True)
    entry.update(seconds=perf_counter()-start, exit=result.returncode, diagnostics=result.stderr)
    if result.returncode:
        raise RuntimeError(result.stderr)
    if expected and not re.search(r"encoder\s*:\s*Lavc\S*\s+" + expected + r"\b", result.stderr):
        raise RuntimeError(f"No output encoder confirmation for {expected}")
    return result.stderr


def sample():
    raw = capture(["nvidia-smi", "-i", "0", "--query-gpu=memory.used,utilization.encoder,power.draw",
                   "--format=csv,noheader,nounits"])
    return [float(v) if re.fullmatch(r"[\d.]+", v.strip()) else None for v in raw.split(",")]


def export(name, spans, portrait, path, record):
    log = record["commands"] = []
    samples = []
    stop = threading.Event()

    def monitor():
        while not stop.is_set():
            try:
                reading = sample()
            except (OSError, subprocess.SubprocessError):
                return
            if not stop.is_set():
                samples.append(reading)
            stop.wait(.35)

    record["before"] = sample()
    thread = threading.Thread(target=monitor)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            parts = []
            for i, span in enumerate(spans):
                part = path if portrait else Path(tmp)/f"part{i}.mkv"
                run_ff(command(name, span, portrait, part), log, encoder(name)[1])
                if not portrait:
                    verify_duration(probe_clip(part), span["duration"])
                    parts.append(part)
            if not portrait:
                listing = Path(tmp)/"concat.txt"
                content = "".join(f"file '{p.name}'\n" for p in parts)
                record["concat"] = content
                listing.write_text(content, encoding="utf8")
                run_ff(FF + ["-f", "concat", "-safe", "1", "-i", str(listing)] +
                       MAP + ["-c:v", "copy"] + FINAL + [str(path)], log)
    finally:
        stop.set()
        thread.join()
        record["telemetry"] = samples
    record["seconds"] = sum(item["seconds"] for item in log)


def verify_grid(pts, count, hz, tolerance):
    if len(pts) != count or not pts:
        raise ValueError("Missing frames")
    drift = max(abs(t-i/hz) for i, t in enumerate(pts))
    if not all(math.isfinite(t) for t in pts) or drift > tolerance or any(
            a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError(f"Unexpected presentation timestamps: {drift}")
    return drift


def inspect(path, duration, portrait):
    data = json.loads(capture(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                               "-of", "json", str(path)]))
    v, a = data["streams"]
    fmt = data["format"]
    dims = (1080, 1920) if portrait else (1920, 1080)
    rate = 44100 if portrait else 48000
    count = round(duration*60)
    if (v["codec_name"] != "h264" or v["pix_fmt"] != "yuv420p" or
            (v["width"], v["height"]) != dims or v["sample_aspect_ratio"] != "1:1" or
            a["codec_name"] != "aac" or int(a["sample_rate"]) != rate or a["channels"] != 2 or
            "mp4" not in fmt["format_name"] or int(v["nb_frames"]) != count or
            Fraction(v["r_frame_rate"]) != 60 or abs(float(Fraction(v["avg_frame_rate"]))-60) > .01):
        raise ValueError("Unexpected output streams")
    verify_duration(dict(duration_seconds=float(fmt["duration"]), streams=[v, a]), duration)
    if (max(abs(float(s["start_time"])) for s in (v, a)) > .025 or
            max(abs(float(s["duration"])-duration) for s in (v, a)) > .05 or
            abs(float(a["duration"])-float(v["duration"])) > .05):
        raise ValueError("A/V duration or start mismatch")
    with path.open("rb") as handle:
        header = handle.read(1024*1024)
    if not 0 < header.find(b"moov") < header.find(b"mdat"):
        raise ValueError("Expected fast-start MP4")
    cmd = ["ffprobe", "-v", "error", "-show_frames", "-show_entries",
           "frame=media_type,pts_time,nb_samples", "-of", "json", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    if proc.stderr.strip():
        raise ValueError(proc.stderr)
    frames = json.loads(proc.stdout)["frames"]
    video = [float(f["pts_time"]) for f in frames if f["media_type"] == "video"]
    audio = [f for f in frames if f["media_type"] == "audio"]
    drift = verify_grid(video, count, 60, .002)
    elapsed = 0
    audio_drift = 0
    for frame in audio:
        audio_drift = max(audio_drift, abs(float(frame["pts_time"])-elapsed/rate))
        elapsed += frame["nb_samples"]
    if audio_drift > .002 or abs(elapsed/rate-duration) > .05:
        raise ValueError("Audio timeline mismatch")
    digest = capture(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
                      "-c:v", "copy", "-f", "hash", "-"])
    return dict(probe=data, frames=count, video_drift=drift, audio_drift=audio_drift,
                duration=float(fmt["duration"]), size=path.stat().st_size, faststart=True,
                video_bps=int(v["bit_rate"]), audio_bps=int(a["bit_rate"]), video_hash=digest.strip())


def parse_quality(text, vmaf):
    patterns = {"ssim": r"All:([\d.]+)", "psnr_db": r"average:([\d.]+)"}
    if vmaf:
        patterns["vmaf"] = r"VMAF score:\s*([\d.]+)"
    results = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if not match or not math.isfinite(float(match[1])):
            raise ValueError(f"Missing or invalid {key}")
        results[key] = float(match[1])
    return results


def quality(path, spans, portrait, vmaf, log):
    args = FF + ["-xerror", "-i", str(path)]
    graph = []
    for span in spans:
        args += ["-ss", str(span["start"]), "-t", str(span["duration"]), "-i", str(VIDEO)]
    if portrait:
        graph.append("[1:v]" + VERTICAL_FILTER + "[ref]")
    else:
        inputs = "".join(f"[{i+1}:v]" for i in range(len(spans)))
        graph.append(inputs + f"concat=n={len(spans)}:v=1:a=0[ref]")
    # Same 60 Hz grid, no rate conversion. Reject mismatched output PTS before this step.
    grid = "format=yuv420p,settb=1/60,setpts=N"
    filters = ["ssim=shortest=1", "psnr=shortest=1"]
    if vmaf:
        filters.append("libvmaf=n_threads=4:n_subsample=5")
    graph += [f"[ref]{grid},split={len(filters)}" + "".join(f"[r{i}]" for i in range(len(filters))),
              f"[0:v]{grid}[test]"]
    label = "test"
    for i, f in enumerate(filters):
        graph.append(f"[{label}][r{i}]{f}[out{i}]")
        label = f"out{i}"
    text = run_ff(args + ["-filter_complex", ";".join(graph), "-map", f"[{label}]",
                          "-an", "-f", "null", "-"], log)
    counts = re.findall(r"frame=\s*(\d+)", text)
    if not counts or int(counts[-1]) != round(sum(s["duration"] for s in spans)*60):
        raise ValueError("Reference frame count mismatch")
    return parse_quality(text, vmaf)


def summary(rows, base):
    seconds = [r["seconds"] for r in rows]
    wall = median(seconds)
    size = median(r["size"] for r in rows)
    bitrate = median(r["video_bps"] for r in rows)
    return dict(seconds=wall, minimum=min(seconds), maximum=max(seconds),
                fps=rows[0]["frames"]/wall, realtime=rows[0]["duration"]/wall,
                bytes=size, video_bps=bitrate, speedup=speedup(base["seconds"], wall) if base else 1,
                reduction=100*(1-wall/base["seconds"]) if base else 0,
                size_change=100*(size/base["bytes"]-1) if base else 0,
                bitrate_change=100*(bitrate/base["video_bps"]-1) if base else 0)


def destination(name):
    if not re.fullmatch(r"encoding_benchmark_[A-Za-z0-9_-]+", name):
        raise ValueError("Use a fresh encoding_benchmark_ name")
    folder = Path("output")/name
    if folder.with_suffix(".json").exists():
        raise FileExistsError(name)
    folder.mkdir(exist_ok=True)
    if folder.is_symlink() or folder.resolve().parent != Path("output").resolve():
        raise ValueError("Unsafe directory")
    (folder/"trials").mkdir()
    return folder


def benchmark(folder, report):
    tools = encoders()
    if not tools["h264_nvenc"] or not tools["libx264"]:
        raise RuntimeError("Both H.264 encoders required")
    power = (ctypes.c_ubyte * 12)()
    report.update(tools=tools, ffprobe=shutil.which("ffprobe"), smi=capture(["nvidia-smi"]),
                  ac=power[0] if ctypes.windll.kernel32.GetSystemPowerStatus(power) else None,
                  versions=[capture([tool, "-version"]) for tool in ("ffmpeg","ffprobe")],
                  configs={k:encoder(k) for k in CONFIGS}, telemetry_units=["device MiB","encoder %","W"],
                  limitations="FFmpeg wall time only. Device-wide samples. No perceptual or platform validation.")
    vmaf = " libvmaf " in capture(["ffmpeg","-hide_banner","-filters"])
    video, _, short = plan_export(VIDEO, ANALYSIS, export_format="vertical")
    _, _, long = prepare_plan(video, ANALYSIS)
    if short["source"]["fps"] != 60 or long["source"] != short["source"]:
        raise ValueError("Expected same frozen 60 fps source")
    report.update(short=short, long=long, workloads={}, gates={}, vmaf_stride=5 if vmaf else None)
    for name in CONFIGS:
        gate = report["gates"][name] = {}
        path = folder / f"gate_{name}.mp4"
        export(name, [dict(start=short["clips"][0]["start"], duration=5)], True, path, gate)
        gate.update(inspect(path, 5, True))
        print("gate passed", name, flush=True)
    for workload, spans in (("portrait", short["clips"][:1]), ("longform", long["segments"])):
        portrait = workload == "portrait"
        results = report["workloads"][workload] = {k:dict(trials=[]) for k in CONFIGS}
        duration = sum(r["duration"] for r in spans)
        for i in range(3):
            for name in CONFIGS[i:] + CONFIGS[:i]:
                path = folder / f"{workload}_{name}_{i+1}.mp4"
                row = dict(path=str(path))
                results[name]["trials"].append(row)
                export(name, spans, portrait, path, row)
                row.update(inspect(path, duration, portrait))
                row.update(fps=row["frames"]/row["seconds"], realtime=row["duration"]/row["seconds"])
                save(path.with_suffix(".json"), row)
                print(path.name, round(row["seconds"], 3), row["size"], flush=True)
        cache = {}
        for name, group in results.items():
            group["summary"] = summary(group["trials"], results["x264"].get("summary"))
            for row in group["trials"]:
                key = row["video_hash"]
                if key not in cache:
                    log = row["quality_commands"] = []
                    cache[key] = quality(row["path"], spans, portrait, vmaf, log)
                row["quality"] = cache[key]
            print(workload, name, group["trials"][0]["quality"], flush=True)


def recommendation(report):
    # Throughput-only recommendation. No quality equivalence or production policy.
    choices = {work: min(("p4", "p6"), key=lambda k: group[k]["summary"]["seconds"])
               for work, group in report["workloads"].items()}
    return dict(lowest_median_nvenc_time=choices,
                scope="Experimental throughput only. Review quality and file size separately.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="encoding_benchmark_10h3")
    folder = destination(parser.parse_args().name)
    report = dict(status="failed")
    try:
        benchmark(folder/"trials", report)
        report["recommendation"] = recommendation(report)
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(folder.with_suffix(".json"), report)


if __name__ == "__main__":
    main()
