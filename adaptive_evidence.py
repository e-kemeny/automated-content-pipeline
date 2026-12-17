"""10C descriptive evidence for the entire expanded pool. No media access."""
import argparse
import math
from pathlib import Path
from statistics import fmean, median, pstdev

from adaptive_discovery import discover
from dense_observations import CLOCKS
from highlight_evaluation import digest, publish
from multimodal_timeline import read_json
from source_identity import canonical


def index_bins(rows, field, duration):
    if rows is None:
        return None
    values = {}
    for row in rows:
        t, x = row["second"], row[field]
        if type(t) is not int or not 0 <= t < duration or t in values:
            raise ValueError("Invalid or duplicate second")
        if (type(x) not in (int, float) or not math.isfinite(x)
                or not 0 <= x <= (1 if field == "score" else 32768)):
            raise ValueError("Invalid activity measurement")
        values[t] = x
    return values


def interval(start, end, streams, centers, scenes):
    ticks = range(start, math.ceil(end))
    result = dict(start=start, end=end, expected_bins=len(ticks))
    active = {}
    for name, stream in streams.items():
        observed = {t: stream[t] for t in ticks if stream is not None and t in stream}
        values = list(observed.values())
        run = longest = 0
        active[name] = {}
        for t in ticks:
            if t in observed:
                active[name][t] = observed[t] > centers[name]
            run = run + 1 if active[name].get(t) else 0
            longest = max(longest, run)
        result[name] = dict(count=len(values), missing_seconds=[t for t in ticks if t not in observed],
                            mean=fmean(values) if values else None,
                            peak=max(values) if values else None,
                            stddev=pstdev(values) if values else None,
                            longest_above_median_bins=longest if values else None)
    audio, motion = active["audio"], active["motion"]
    paired = sorted(audio.keys() & motion.keys())
    counts = dict(both=0, audio_only=0, motion_only=0, neither=0)
    for t in paired:
        label = ("both" if motion[t] else "audio_only") if audio[t] else (
            "motion_only" if motion[t] else "neither")
        counts[label] += 1
    result["paired"] = dict(count=len(paired), fractions={
        k: n / len(paired) if paired else None for k, n in counts.items()})
    cuts = None if scenes is None else [r["time"] for r in scenes if start <= r["time"] < end]
    result["scene_times"] = cuts
    result["cuts_per_second"] = len(cuts)/(end-start) if cuts is not None and end > start else None
    return result


def extract(discovery, dense, *, before=5, radius=2, after=5):
    if any(type(x) is not int or x < 1 for x in (before, radius, after)):
        raise ValueError("Expected positive integer context lengths")
    config = discovery["config"]
    replay = discover(dense, **{k: config[k] for k in ("before", "after", "limit", "separation")})
    core = {k: v for k, v in discovery.items() if k != "evaluation"}
    if canonical(core) != canonical(replay):
        raise ValueError("Discovery source, provenance or candidate mismatch")
    full = dense["full_observations"]
    duration = replay["source_video"]["duration_seconds"]
    streams = dict(audio=index_bins(full["audio"]["amplitude_rows"], "volume", duration),
                   motion=index_bins(dense["motion_rows"], "score", duration))
    centers = {k: median(v.values()) if v else None for k, v in streams.items()}
    scene = full["scene_changes"]
    scenes = sorted(scene["data"], key=lambda r: r["time"]) if scene["status"] == "analyzed" else None
    candidates = []
    for row in replay["expanded"]:
        t = row["second"]
        edges = [max(0, t-radius-before), max(0, t-radius),
                 min(duration, t+radius+1), min(duration, t+radius+1+after)]
        spans = {name: interval(left, right, streams, centers, scenes)
                 for name, left, right in zip(("before", "during", "after"), edges, edges[1:])}
        changes = {}
        for a, b in (("before", "during"), ("during", "after")):
            delta = {}
            for name in streams:
                x, y = spans[a][name]["mean"], spans[b][name]["mean"]
                delta[name] = y-x if None not in (x, y) else None
            changes[f"{b}_minus_{a}"] = delta
        candidates.append(dict({k: v for k, v in row.items() if k != "context"},
                               intervals=spans, mean_changes=changes))
    return dict(schema_version=1, artifact_type="adaptive-evidence",
                source_video=replay["source_video"], provenance=replay["provenance"],
                discovery_sha256=digest(core), discovery_config=config,
                config=dict(before=before, radius=radius, after=after, units="seconds"),
                clocks=CLOCKS, recording_medians=centers,
                modalities=dict(audio=full["audio"]["status"], motion="analyzed",
                                scene=scene["status"], visual=dense["visual"]["status"]),
                limitations=["Nominal seconds only. Clock offsets unverified.",
                             "Partial bins count once. Scene detections are thresholded.",
                             "Above-median activity does not identify gameplay events."],
                candidates=candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("discovery", type=Path)
    parser.add_argument("dense", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    for name, default in dict(before=5, radius=2, after=5).items():
        parser.add_argument("--" + name, type=int, default=default)
    args = parser.parse_args()
    try:
        report = extract(read_json(args.discovery), read_json(args.dense),
                         before=args.before, radius=args.radius, after=args.after)
        publish(report, args.output, [args.discovery, args.dense])
        print("Expanded anchors:", [r["second"] for r in report["candidates"]])
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
