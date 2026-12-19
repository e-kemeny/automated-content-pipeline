"""Offline 10E.1 audit of cached evidence, without labels or inference."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import correlation, fmean, median, pstdev

from adaptive_semantics import extend
from evaluation_v2 import _interval_union
from highlight_evaluation import digest, publish
from language_scoring import context_prompt, parse_scores
from multimodal_timeline import number, read_json
from semantic_clip import MODEL_REVISION, PROMPTS, timeline_runs
from shared_analysis import LANGUAGE_SIGNALS
from source_identity import canonical


def stats(values):
    xs = [number(x) for x in values]
    if not xs:
        return None
    return dict(n=len(xs), minimum=min(xs), maximum=max(xs), mean=fmean(xs),
                median=median(xs), population_sd=pstdev(xs), unique=len(set(xs)))


def language(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row["scores"][k] for k in LANGUAGE_SIGNALS)].append(row["index"])
    columns = {k: [r["scores"][k] for r in rows] for k in LANGUAGE_SIGNALS}
    correlations = {}
    for a, b in combinations(columns, 2):
        x, y = columns[a], columns[b]
        correlations[a + "/" + b] = (correlation(x, y) if min(len(set(x)), len(set(y))) > 1
                                      else None)
    repeated = sum(len(g) for g in groups.values() if len(g) > 1)
    n = len(rows)
    return dict(rows=rows, complete=n, dimensions={
        k: dict(summary=stats(xs), frequency={str(x): count for x, count in Counter(xs).items()})
        for k, xs in columns.items()}, pearson=correlations,
        vectors=[dict(scores=dict(zip(LANGUAGE_SIGNALS, key)), indices=indices)
                 for key, indices in groups.items()],
        repeated_rows=repeated, repeated_percent=100*repeated/n if n else None,
        beyond_first=n-len(groups), beyond_first_percent=100*(n-len(groups))/n if n else None)


def check_raw(shared):
    channels = shared["language"]
    segments = shared["transcript"]["data"]
    rows = []
    for i, segment in enumerate(segments):
        scores = {}
        for name, channel in channels.items():
            if channel["status"] == "not_analyzed":
                continue
            row = channel["data"][i]
            if row["status"] != "scored":
                continue
            expected = context_prompt(segments, i, channel["provenance"]["topic"])
            parsed = parse_scores(row["raw_output"])
            if row["input_prompt"] != expected or parsed[name] != row["score"] or (scores and scores != parsed):
                raise ValueError("Cached language output or prompt mismatch")
            scores = parsed
        if scores and all(c["data"] and c["data"][i]["status"] == "scored" for c in channels.values()):
            rows.append(dict(index=i, scores=scores, excerpt=segment["text"].strip()[:100],
                             raw=channels["reaction"]["data"][i]["raw_output"]))
    return language(rows)


def visual(frames, duration, provenance):
    if frames is None:
        return None
    if provenance["prompts"] != PROMPTS or provenance["model_revision"] != MODEL_REVISION:
        raise ValueError("Unexpected CLIP contract")
    runs = timeline_runs(frames, duration)
    labels = Counter(r["label"] for r in frames)
    margins = []
    for frame in frames:
        top = sorted((s["zero_shot_score"] for s in frame["scores"].values()), reverse=True)
        margins.append(top[0]-top[1])
    return dict(labels={k: labels[k] for k in PROMPTS},
                winning_softmax=stats(r["winning_score"] for r in frames),
                top_two_margin=stats(margins),
                per_prompt={k: {field: stats(r["scores"][k][field] for r in frames)
                                for field in ("similarity", "zero_shot_score")} for k in PROMPTS},
                neighbors=max(0, len(frames)-1), repeated_neighbors=len(frames)-len(runs),
                runs=[dict(label=r["label"], start=r["start"], end=r["end"],
                           count=len(r["samples"])) for r in runs])


def speech(segments, duration):
    if segments is None:
        return None
    lengths = [s["end"]-s["start"] for s in segments]
    union = _interval_union(segments)
    gaps = []
    cursor = covered = 0
    for span in union:
        if cursor < span["start"]:
            gaps.append([cursor, span["start"]])
        covered += span["end"]-span["start"]
        cursor = span["end"]
    if cursor < duration:
        gaps.append([cursor, duration])
    return dict(durations=stats(lengths), gaps=gaps, covered_seconds=covered,
                coverage=covered/duration, excess_overlap_seconds=max(0, sum(lengths)-covered),
                timed_words=sum(len(s.get("metadata", {}).get("words", [])) for s in segments))


def audit(report, discovery, dense, shared):
    base = report["evidence"]
    if canonical(extend(base, discovery, dense, shared)) != canonical(report):
        raise ValueError("Inconsistent 10D report")
    source = base["source_video"]
    duration = source["duration_seconds"]
    frames = report["clip_hypotheses"]
    uses = defaultdict(list)
    candidates = []
    for row in report["candidates"]:
        spans = {}
        for key, span in row["intervals"].items():
            hits = span["segments"]
            for h in hits or []:
                uses[h["index"]].append([row["second"], key])
            indices = span["frame_indices"]
            spans[key] = dict(coverage=span["coverage"], segments=hits,
                              labels=None if indices is None else dict(Counter(frames[i]["label"] for i in indices)))
        candidates.append(dict(id=row["id"], second=row["second"], spans=spans))
    return dict(schema_version=1, artifact_type="evidence-quality", source_video=source,
                semantics_sha256=digest(report), shared_sha256=report["shared_sha256"],
                evidence_sha256=report["evidence_sha256"], channels=report["channels"],
                language=check_raw(shared), clip=visual(frames, duration, report["channels"]["clip"]["provenance"]),
                transcript=speech(None if report["segments"] is None else shared["transcript"]["data"], duration),
                multi_span_segments={str(i): v for i, v in uses.items() if len(v) > 1},
                candidates=candidates, guidance=[
                    "Inspect coverage and continuous signals on raw sessions.",
                    "Repeated vectors can limit discrimination. Compare indexed excerpts.",
                    "Exclude unvalidated prompt winners and text scores from decisions.",
                    "ASR spans can include pauses. Temporal overlap cannot verify meaning."])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("semantics", "discovery", "dense", "shared"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.semantics, args.discovery, args.dense, args.shared]
    try:
        publish(audit(*(read_json(path) for path in paths)), args.output, paths)
    except (ValueError, TypeError, OSError, KeyError, AttributeError) as exc:
        parser.error(str(exc))
