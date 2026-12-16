"""10B offline proposal experiment. No media access or production selection changes."""
import argparse
import math
from pathlib import Path
from statistics import median

from dense_to_shared import adapt
from evaluate_candidate_events import compare
from highlight_evaluation import publish
from multimodal_timeline import read_json
from shared_analysis import create_analysis, load_analysis, signal
from source_identity import canonical


def motion_peaks(rows, scenes, duration, separation=15, limit=5):
    if not math.isfinite(duration) or duration <= 0 or separation <= 0 or not 1 <= limit <= 5:
        raise ValueError("Invalid duration, separation or proposal limit")
    if not rows:
        return [], "missing" if rows is None else "empty"
    values = {}
    for row in rows:
        t, value = row["second"], row["score"]
        if type(t) is not int or not 0 <= t < duration or t in values:
            raise ValueError("Invalid or duplicate motion timestamp")
        if type(value) not in (int, float) or not 0 <= value <= 1:
            raise ValueError("Invalid motion score")
        values[t] = value
    middle = median(values.values())
    peak = max(values.values())
    if peak == min(values.values()):
        return [], "constant"
    threshold = (middle + peak) / 2
    cuts = {math.floor(row["time"]) for row in scenes}
    runs = []
    for t in sorted(values):
        if t in cuts or values[t] <= middle or values[t] < threshold:
            continue
        if not runs or t != runs[-1][-1] + 1:
            runs.append([])
        runs[-1].append(t)
    proposals = []
    for run in runs:
        if len(run) < 2:
            continue
        anchor = max(run, key=values.get)
        proposals.append(dict(second=anchor, score=values[anchor],
                              relative_score=values[anchor] / peak,
                              threshold=threshold, support=[run[0], min(duration, run[-1]+1)]))
    kept = []
    for row in sorted(proposals, key=lambda p: (-p["score"], p["second"])):
        if all(abs(row["second"] - p["second"]) >= separation for p in kept):
            kept.append(row)
            if len(kept) == limit:
                break
    return kept, "detected" if kept else "no_sustained_peak"


def discover(dense, shared=None, *, before=10, after=5, separation=15, limit=5):
    if any(type(x) is not int or x < 1 for x in (before, after, separation, limit)):
        raise ValueError("Expected positive integer settings")
    # adapt validates the complete cache and replays the frozen selection without decoding.
    source = dense["full_observations"]["source_video"]
    baseline = adapt(dense, source["path"], "dense.json")
    windows = baseline["candidate_windows"]
    if shared is not None:
        for key in ("sha256", "size_bytes", "duration_seconds", "width", "height", "fps"):
            if source.get(key) != shared["source_video"].get(key):
                raise ValueError("Shared source mismatch")
        supplied = shared["candidate_windows"]
        if (supplied["status"] != "analyzed" or canonical(supplied["data"]) != canonical(windows["data"])
                or supplied["provenance"].get("dense_content_sha256") != dense["content_sha256"]
                or supplied["provenance"].get("detector") != "Audio-only"):
            raise ValueError("Shared baseline or dense provenance mismatch")
    duration = source["duration_seconds"]
    audio = windows["data"]
    streams = dict(audio=baseline["acoustic"]["audio_activity"],
                   motion=baseline["visual"]["motion"], scene=baseline["visual"]["scene_changes"])
    peaks, status = motion_peaks(streams["motion"]["data"], streams["scene"]["data"],
                                 duration, separation, limit)
    pool = {a["second"]: dict(second=a["second"], route="audio", audio=a, motion=[]) for a in audio}
    novel = []
    for p in peaks:
        t = p["second"]
        nearest = min(
            (a["second"] for a in audio), key=lambda s: (abs(t-s), s))
        if abs(t-nearest) < separation:
            pool[nearest]["route"] = "both"
            pool[nearest]["motion"].append(p)
        else:
            pool[t] = dict(second=t, route="motion", motion=[p])
            novel.append(t)
    expanded = []
    for t, row in sorted(pool.items()):
        start, end = max(0, t-before), min(duration, t+after)
        context = dict(start=start, end=end)
        for name, stream in streams.items():
            key = "time" if name == "scene" else "second"
            context[name] = dict(status=stream["status"], data=[
                r for r in stream["data"] if start <= r[key] < end])
        expanded.append(dict(row, id=f"{source['sha256']}:{t}", context=context))
    reserved = novel[:2]
    strongest = sorted(audio, key=lambda a: (-a["score"], a["second"]))
    equal = sorted(reserved + [a["second"] for a in strongest[:5-len(reserved)]])
    provenance = dict(windows["provenance"])
    provenance.pop("dense_cache", None)
    return dict(schema_version=1, artifact_type="adaptive-discovery", source_video=source,
                provenance=provenance, config=dict(before=before, after=after, separation=separation,
                limit=limit, motion_slots=2, min_bins=2, threshold="midpoint of median and max"),
                audio=audio, motion=peaks, motion_status=status, expanded=expanded,
                equal_budget_seconds=equal, counts=dict(audio=len(audio), motion=len(peaks),
                merged=len(peaks)-len(novel), new=len(novel), expanded=len(expanded), equal=len(equal)))


def evaluate(report, annotations):
    results = {}
    for name, seconds in (("audio", [p["second"] for p in report["audio"]]),
                          ("expanded", [p["second"] for p in report["expanded"]]),
                          ("equal", report["equal_budget_seconds"])):
        analysis = create_analysis(report["source_video"])
        analysis["candidate_windows"] = signal([dict(start=t, end=t, second=t) for t in seconds])
        results[name] = compare(analysis, annotations)
    missed = set(results["audio"]["unmatched"])
    for name in ("expanded", "equal"):
        results[name]["additional_regions"] = sorted(missed - set(results[name]["unmatched"]))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dense", type=Path)
    for name in ("analysis", "annotations", "output"):
        parser.add_argument("--" + name, type=Path, required=name == "output")
    for name, default in dict(before=10, after=5, separation=15, limit=5).items():
        parser.add_argument("--" + name, type=int, default=default)
    args = parser.parse_args()
    try:
        report = discover(read_json(args.dense), load_analysis(args.analysis) if args.analysis else None,
                          before=args.before, after=args.after, separation=args.separation, limit=args.limit)
        if args.annotations:
            report["evaluation"] = evaluate(report, read_json(args.annotations))
        publish(report, args.output, [p for p in (args.dense, args.analysis, args.annotations) if p])
        print(report["counts"])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
