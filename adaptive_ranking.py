"""Offline experimental ranking of the complete 10B pool."""
import argparse
from math import fsum
from pathlib import Path

from adaptive_evidence import extract
from highlight_evaluation import digest, publish
from multimodal_timeline import number, read_json
from source_identity import canonical

FEATURES = ("audio", "motion", "continuity", "joint")


def measurements(span):
    n = span["expected_bins"]
    audio, motion, paired = (span[k] for k in ("audio", "motion", "paired"))
    run = motion["longest_above_median_bins"]
    return dict(audio=audio["mean"] if n and audio["count"] == n else None,
                motion=motion["mean"] if n and motion["count"] == n else None,
                continuity=run/n if n and motion["count"] == n and run is not None else None,
                joint=paired["fractions"]["both"] if n and paired["count"] == n else None)


def rank(candidates, weights=None, top_five=False):
    weights = dict.fromkeys(FEATURES, .25) if weights is None else weights
    if (not isinstance(weights, dict) or set(weights) != set(FEATURES)
            or any(number(x) < 0 for x in weights.values()) or not any(weights.values())):
        raise ValueError("Supply four finite nonnegative weights with a positive total")
    rows = [dict(id=c["id"], second=c["second"], route=c["route"],
                 raw=measurements(c["intervals"]["during"])) for c in candidates]
    ranges, excluded = {}, {}
    for key in FEATURES:
        xs = [number(r["raw"][key]) for r in rows if r["raw"][key] is not None]
        if not weights[key]:
            excluded[key] = "disabled"
        elif not xs or len(xs) != len(rows):
            excluded[key] = "incomplete"
        elif min(xs) == max(xs):
            excluded[key] = "constant"
        else:
            ranges[key] = (min(xs), max(xs))
    # Scale first to avoid overflow when summing large relative weights.
    scale = max((weights[k] for k in ranges), default=1)
    total = fsum(weights[k]/scale for k in ranges)
    effective = {k: (weights[k]/scale)/total for k in ranges}
    for row in rows:
        normalized = {k: (row["raw"][k]-lo)/(hi-lo) for k, (lo, hi) in ranges.items()}
        contributions = {k: x*effective[k] for k, x in normalized.items()}
        row.update(normalized=normalized, contributions=contributions,
                   score=fsum(contributions.values()) if contributions else None)
    rows.sort(key=lambda r: (-(r["score"] or 0), r["second"], r["id"]))
    result = dict(weights=weights, effective_weights=effective, ranges=ranges,
                  excluded=excluded, ranked=rows)
    if top_five:
        result["top_five_seconds"] = [r["second"] for r in rows[:5]] if effective else []
    return result


def build(discovery, dense, evidence, semantics, **options):
    config = evidence["config"]
    replay = extract(discovery, dense, **{k: config[k] for k in ("before", "radius", "after")})
    checksum = digest(evidence)
    def anchors(doc):
        return [(c["id"], c["second"]) for c in doc["candidates"]]

    if (canonical(replay) != canonical(evidence)
            or semantics["artifact_type"] != "adaptive-semantics" or semantics["schema_version"] != 1
            or semantics["evidence_sha256"] != checksum or digest(semantics["evidence"]) != checksum
            or anchors(semantics) != anchors(evidence)):
        raise ValueError("Incompatible evidence or candidate mapping")
    return dict(schema_version=1, artifact_type="adaptive-ranking",
                source_video=evidence["source_video"], config=config,
                discovery_sha256=evidence["discovery_sha256"], evidence_sha256=checksum,
                semantics_sha256=digest(semantics),
                **rank(evidence["candidates"], **options))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("discovery", "dense", "evidence", "semantics"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--weights", type=float, nargs=4, metavar=FEATURES)
    parser.add_argument("--top-five", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.discovery, args.dense, args.evidence, args.semantics]
    try:
        weights = dict(zip(FEATURES, args.weights)) if args.weights else None
        result = build(*(read_json(p) for p in paths), weights=weights, top_five=args.top_five)
        publish(result, args.output, paths)
        for row in result["ranked"]:
            print(row["second"], row["score"], row["contributions"])
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        parser.error(str(exc))
