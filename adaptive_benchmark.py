"""Offline, single-recording benchmark. No media, inference or tuning."""
import argparse
from collections import Counter
from pathlib import Path

import adaptive_boundaries
import adaptive_ranking
import adaptive_semantics
import blind_boundaries
import ranking_ablation
import recording_review
from evaluation import evaluate_predictions
from highlight_evaluation import digest, publish
from multimodal_timeline import number, read_json
from source_identity import canonical

FILES = dict(discovery="adaptive_discovery_10b", evidence="adaptive_evidence_10c",
             semantics="adaptive_semantics_10d", ranking="adaptive_ranking_10e2b",
             ablation="ranking_ablation_10e3a", boundaries="adaptive_boundaries_10f1")


def unavailable(reason):
    return dict(status="unavailable", reason=reason)


def require_match(actual, expected, name):
    if canonical(actual) != canonical(expected):
        raise ValueError(f"Incompatible {name}")


def labels(review, source, split):
    if review is None:
        return [], "No independent recording review"
    coverage = recording_review.validate(review)
    claims = review["source_video_identity"]["claims"]
    if review["split"] != split or any(source[k] != v for k, v in claims.items()):
        raise ValueError("Review source or split mismatch")
    if not coverage["complete"]:
        return [], "Partial recording review"
    regions = sorted({(e["start_seconds"], e["end_seconds"]) for e in review["events"]
                      if e["certainty"] == "certain"})
    return regions, None if regions else "No certain event regions"


def discovery_metrics(seconds, regions, reason):
    result = dict(seconds=seconds, count=len(seconds),
                  repeated_timestamps=sorted(t for t, n in Counter(seconds).items() if n > 1))
    if reason:
        result["event_metrics"] = unavailable(reason)
    else:
        metrics = evaluate_predictions(seconds, regions, tolerance=0)
        misses = [t for t, region in metrics["matches"] if region is None]
        metrics.update(unmatched_predictions=misses,
                       duplicate_hits=[t for t in misses if any(a <= t <= b for a, b in regions)])
        result["event_metrics"] = metrics
    return result


def rankings(ablation, regions, reason):
    k = ablation["budget"]
    frozen = ablation["frozen_audio"]["selected_seconds"]
    runs = ablation["runs"]
    result = {}
    for name in ("frozen", "audio", "audio_motion", "full"):
        run = runs.get(name)
        selected = run["top_five_seconds"] if run else frozen
        if len(selected) != k or len(set(selected)) != k:
            raise ValueError(f"{name} cannot meet equal selection budget")
        if reason:
            metrics = unavailable(reason)
        else:
            scores = evaluate_predictions(selected, regions, tolerance=0)
            metrics = dict(precision_at_k=scores["precision"], recall_at_k=scores["recall"])
        result[name] = dict(selected=selected, event_metrics=metrics,
                            order=[r["second"] for r in run["ranked"]] if run else None,
                            vs_frozen=ranking_ablation.selection(selected, frozen),
                            vs_full=ranking_ablation.selection(selected, runs["full"]["top_five_seconds"]))
    return dict(k=k, systems=result, ablations={name: r["vs_full"] for name, r in runs.items()})


def boundary_metrics(plan, key, responses):
    if (key is None) != (responses is None):
        raise ValueError("Supply both blind key and responses")
    generated, blank = blind_boundaries.manifests(plan, key["seed"] if key else 0)
    if key is not None:
        require_match(key, generated, "blind key")
    summary = blind_boundaries.summarize(generated, blank if responses is None else responses)
    pairs = summary["paired"]
    return dict(eligible=summary["eligible"], identical=len(summary["identical"]),
                clips=[dict(second=r["second"], fixed=r["original"]["duration"],
                            adaptive=r["proposed"]["duration"], context_delta=r["context_delta"])
                       for r in plan["candidates"]],
                eligible_duration_delta=summary["duration_delta"], responses=summary["responses"],
                preferences=summary["votes"] if summary["responses"] else unavailable("No preferences"),
                paired={k: v if v["n"] else unavailable("No paired ratings") for k, v in pairs.items()})


def performance(channels, measurements, signature):
    stages = {}
    for stage, channel in (("transcription", "transcript"), ("language", "reaction"), ("clip", "clip")):
        p = channels[channel]["provenance"]
        times = {k: p[k] for k in ("processing_seconds", "runtime_seconds", "inference_seconds",
                                   "model_setup_seconds", "extraction_seconds") if p.get(k) is not None}
        stages[stage] = dict(device=p.get("device"), **times) if times else unavailable("No cached timing")
    result = dict(historical_stages=stages, cached_aggregation=unavailable("Runner not timed"),
                end_to_end=unavailable("No complete pipeline timing"),
                peak_rss_bytes=unavailable("No memory trace"),
                gpu=unavailable("No GPU runtime or peak VRAM measurement supplied"))

    if measurements is not None:
        require_match(measurements["semantics_sha256"], signature, "measurement identity")
        for row in measurements["runs"]:
            if (row["device"] not in ("cpu", "gpu") or row["mode"] not in ("cached_aggregation", "end_to_end")
                    or number(row["seconds"]) < 0):
                raise ValueError("Invalid runtime measurement")
            for field in ("peak_rss_bytes", "peak_vram_bytes"):
                if field in row and (type(row[field]) is not int or row[field] < 0):
                    raise ValueError("Invalid memory measurement")
        for field in result.keys() - {"historical_stages"}:
            runs = [r for r in measurements["runs"] if field in (r["device"], r["mode"])
                    or (field == "peak_rss_bytes" and field in r)]
            if runs:
                result[field] = runs
    return result


def benchmark(data, split):
    if split not in recording_review.SPLITS:
        raise ValueError("Invalid split")
    discovery, evidence, semantics, ranking, ablation, boundaries = (data[k] for k in FILES)
    dense = data["dense"]
    require_match(semantics, adaptive_semantics.extend(evidence, discovery, dense, data["shared"]), "10D")
    inputs = discovery, dense, evidence, semantics
    require_match(ranking, adaptive_ranking.build(*inputs, top_five=True), "ranking")
    require_match(ablation, ranking_ablation.experiment(*inputs), "ablation")
    require_match(boundaries, adaptive_boundaries.plan(*inputs, ranking), "boundaries")
    source = evidence["source_video"]
    regions, reason = labels(data.get("review"), source, split)
    return dict(schema_version=1, artifact_type="adaptive-benchmark", split=split, source_video=source,
                inputs={k: digest(v) for k, v in data.items()},
                discovery={k: discovery_metrics([r["second"] for r in discovery[k]], regions, reason)
                           for k in ("audio", "expanded")},
                ranking=rankings(ablation, regions, reason),
                boundaries=boundary_metrics(boundaries, data.get("key"), data.get("responses")),
                performance=performance(semantics["channels"], data.get("measurements"), digest(semantics)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", required=True, choices=recording_review.SPLITS)
    for field in ("dense", "shared", "review", "key", "responses", "measurements", "output"):
        parser.add_argument("--"+field, type=Path, required=field in ("dense", "shared", "output"))
    args = parser.parse_args()
    paths = {k: args.folder/(v+".json") for k, v in FILES.items()}
    paths.update({k: vars(args)[k] for k in ("dense", "shared", "review", "key", "responses", "measurements") if vars(args)[k]})
    try:
        result = benchmark({k: read_json(p) for k, p in paths.items()}, args.split)
        publish(result, args.output, list(paths.values()))
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))
