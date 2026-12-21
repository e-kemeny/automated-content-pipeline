"""Controlled offline ranking comparisons. No labels or media inputs."""
import argparse
from itertools import combinations
from pathlib import Path
from statistics import correlation

from adaptive_ranking import FEATURES, build, rank
from highlight_evaluation import publish
from multimodal_timeline import read_json

ABLATIONS = {
    "audio": ("audio",),
    "motion_continuity": ("motion", "continuity"),
    "audio_motion": ("audio", "motion"),
    "without_continuity": ("audio", "motion", "joint"),
    "without_joint": ("audio", "motion", "continuity"),
}


def pearson(x, y):
    if min(len(set(x)), len(set(y))) < 2:
        return None
    return correlation(x, y)


def midranks(rows):
    # Input is already sorted by the ranker. Average one-based tied positions.
    positions = {}
    start = 0
    while start < len(rows):
        end = start + 1
        while end < len(rows) and rows[end]["score"] == rows[start]["score"]:
            end += 1
        for row in rows[start:end]:
            positions[row["id"]] = (start + 1 + end)/2 if row["score"] is not None else None
        start = end
    return positions


def selection(seconds, reference):
    current, other = set(seconds), set(reference)
    return dict(overlap=len(current & other), added=sorted(current-other),
                dropped=sorted(other-current))


def compare(run, full):
    base = midranks(full["ranked"])
    positions = midranks(run["ranked"])
    if base.keys() != positions.keys():
        raise ValueError("Different candidate pools")
    x = list(base.values())
    y = [positions[k] for k in base]
    changes = []
    for row in run["ranked"]:
        key = row["id"]
        a, b = base[key], positions[key]
        changes.append(dict(second=row["second"], midrank=b,
                            shift=None if None in (a, b) else b-a))
    return dict(spearman=None if None in x+y else pearson(x, y), ranks=changes,
                **selection(run["top_five_seconds"], full["top_five_seconds"]))


def experiment(discovery, dense, evidence, semantics):
    full = build(discovery, dense, evidence, semantics, top_five=True)
    pool = evidence["candidates"]
    runs = {}
    for name, enabled in ABLATIONS.items():
        weights = {key: int(key in enabled) for key in FEATURES}
        runs[name] = rank(pool, weights, top_five=True)
    runs["full"] = full
    frozen = [row["second"] for row in discovery["audio"]]
    for run in runs.values():
        selected = run["top_five_seconds"]
        run["excluded_seconds"] = sorted(r["second"] for r in run["ranked"]
                                         if r["second"] not in selected)
        run["vs_full"] = compare(run, full)
        run["vs_frozen_selection"] = selection(selected, frozen)
    features = {}
    for a, b in combinations(FEATURES, 2):
        pairs = [(r["raw"][a], r["raw"][b]) for r in full["ranked"]
                 if None not in (r["raw"][a], r["raw"][b])]
        features[a + "/" + b] = dict(n=len(pairs), pearson=pearson(*zip(*pairs)) if pairs else None)
    return dict(schema_version=1, artifact_type="ranking-ablation", budget=5,
                source_video=full["source_video"], runs=runs, feature_pairs=features,
                frozen_audio=dict(selected_seconds=frozen, windows=discovery["audio"],
                                  provenance=discovery["provenance"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs=4, help="discovery dense evidence semantics")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = experiment(*(read_json(path) for path in args.inputs))
        publish(result, args.output, args.inputs)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
