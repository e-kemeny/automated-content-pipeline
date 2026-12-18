"""10D offline join. No model imports, media decoding or candidate selection changes."""
import argparse
from pathlib import Path

from adaptive_evidence import extract
from dense_observations import visual_input
from evaluation_v2 import _interval_union
from highlight_evaluation import digest, publish
from language_scoring import contract, fingerprint
from multimodal_timeline import check_provenance, number, read_json, reconcile
from shared_analysis import validate_analysis
from source_identity import canonical
from transcription import validate_segments
from windows import temporal_overlap


def segment_table(analysis):
    source = analysis["source_video"]
    transcript = analysis["transcript"]
    check_provenance(transcript["provenance"], source)
    segments = validate_segments(transcript["data"], source["duration_seconds"])
    table = []
    for segment in segments:
        duration = segment["end"] - segment["start"]
        words = len(segment["text"].split())
        if duration <= 0 or not words:
            raise ValueError("Expected nonempty speech over positive time")
        table.append(dict(segment=segment, words=words, words_per_minute=60*words/duration,
                          language={}))
    for name, channel in analysis["language"].items():
        if channel["status"] == "not_analyzed":
            continue
        p = channel["provenance"]
        check_provenance(p, source)
        spec = contract(p.get("topic"))
        if (transcript["status"] != "analyzed" or len(channel["data"]) != len(table)
                or any(p.get(k) != v for k, v in spec.items())
                or p.get("input_signature") != fingerprint(dict(contract=spec, transcript=segments))):
            raise ValueError("Incompatible language model contract or transcript")
        for i, row in enumerate(channel["data"]):
            if row["segment_index"] != i or any(row[k] != segments[i][k] for k in ("start", "end", "text")):
                raise ValueError("Language segment mismatch")
            table[i]["language"][name] = {k: row[k] for k in ("status", "score", "failure_reason")}
    return table


def align(span, segments, frames):
    start, end = span["start"], span["end"]
    hits = []
    if segments is not None:
        for i, item in enumerate(segments):
            seconds = temporal_overlap(span, item["segment"])
            if seconds:
                hits.append(dict(index=i, overlap_seconds=seconds))
    spans = _interval_union([segments[h["index"]]["segment"] for h in hits])
    seconds = sum(temporal_overlap(span, s) for s in spans) if segments is not None else None
    coverage = seconds/(end-start) if seconds is not None and end > start else None
    return dict(speech_seconds=seconds, coverage=coverage,
                segments=hits if segments is not None else None,
                frame_indices=None if frames is None else [
                    i for i, frame in enumerate(frames) if start <= frame["timestamp"] < end])


def extend(evidence, discovery, dense, analysis):
    config = evidence["config"]
    base = extract(discovery, dense, **{k: config[k] for k in ("before", "radius", "after")})
    if canonical(base) != canonical(evidence):
        raise ValueError("10C evidence mismatch")
    validate_analysis(analysis)
    reconcile([dict(source_video=data["source_video"], channels={}, kind="analysis", artifact=name)
               for name, data in (("10C", base), ("shared", analysis))])
    table = segment_table(analysis)
    visual = visual_input(analysis, base["source_video"])
    p = visual["provenance"]
    check_provenance(p, base["source_video"])
    for frame in visual["data"]:
        label = frame["label"]
        if (not isinstance(label, str) or not label.strip() or frame["model_id"] != p["model_id"]
                or not 0 <= number(frame["winning_score"]) <= 1
                or frame["winning_score"] != frame["scores"][label]["zero_shot_score"]):
            raise ValueError("Invalid CLIP observation")
    frames = visual["data"] if visual["status"] == "analyzed" else None
    segments = table if analysis["transcript"]["status"] == "analyzed" else None
    candidates = []
    for row in base["candidates"]:
        spans = {k: align(v, segments, frames) for k, v in row["intervals"].items()}
        changes = {}
        for a, b in (("before", "during"), ("during", "after")):
            x, y = spans[a]["coverage"], spans[b]["coverage"]
            changes[f"{b}_minus_{a}"] = y-x if None not in (x, y) else None
        candidates.append(dict(id=row["id"], second=row["second"], intervals=spans,
                               coverage_changes=changes))
    channels = dict(transcript=analysis["transcript"], clip=visual, **analysis["language"])
    return dict(schema_version=1, artifact_type="adaptive-semantics", evidence=base,
                evidence_sha256=digest(base), shared_sha256=digest(analysis),
                channels={k: dict(status=v["status"], provenance=v["provenance"],
                                  count=len(v["data"])) for k, v in channels.items()},
                segments=segments, clip_hypotheses=frames, candidates=candidates,
                policy="10C half-open seconds, union ASR spans, full-segment whitespace words",
                limitations=["ASR gaps do not prove silence. Speech spans may include pauses.",
                             "Model outputs are hypotheses. No precise gameplay timing inferred."])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence", "discovery", "dense", "analysis"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.evidence, args.discovery, args.dense, args.analysis]
    try:
        report = extend(*(read_json(path) for path in paths))
        publish(report, args.output, paths)
        print("Anchors:", [row["second"] for row in report["candidates"]])
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
