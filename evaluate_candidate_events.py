"""Read-only comparison of shared anchors with independently supplied human events."""
import argparse
import json
from pathlib import Path

from evaluation import evaluate_predictions
from gameplay_events import event_records, validate_annotations
from shared_analysis import load_analysis, validate_analysis


def compare(analysis, annotations):
    analysis = validate_analysis(analysis)
    source = analysis["source_video"]
    validate_annotations(annotations, verified_source=source)
    windows = analysis["candidate_windows"]
    if windows["status"] != "analyzed":
        raise ValueError("Candidate selection unavailable")
    anchors = []
    for row in windows["data"]:
        if "second" not in row:
            raise ValueError("Missing candidate anchor")
        anchors.append(row["second"])

    regions = {}
    excluded = []
    for record in event_records(annotations):
        event = record["event"]
        if event["temporal_precision"] == "clip_level" or event.get("certainty") == "uncertain":
            excluded.append(event["event_id"])
            continue
        bounds = (event["start_seconds"], event["end_seconds"])
        regions.setdefault(bounds, []).append(event["event_id"])

    # One discovery opportunity per distinct time, even for co-timed labels.
    result = evaluate_predictions(anchors, list(regions), tolerance=0)
    result.update(schema_version=1, source_sha256=source["sha256"],
                  annotation_template=annotations["template_id"],
                  excluded_event_ids=sorted(excluded), tolerance_seconds=0,
                  regions=[dict(start=start, end=end, event_ids=sorted(ids))
                           for (start, end), ids in sorted(regions.items())])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", type=Path)
    parser.add_argument("annotations", type=Path)
    args = parser.parse_args()
    try:
        result = compare(load_analysis(args.analysis),
                         json.loads(args.annotations.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
