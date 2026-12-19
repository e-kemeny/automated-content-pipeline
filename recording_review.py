"""Blind source-wide review. Never reads candidates, predictions or media."""
import argparse
from pathlib import Path

from evaluation_v2 import _interval_union
from gameplay_events import identity_claim, nonempty_text
from highlight_evaluation import publish
from multimodal_timeline import number, read_json

SPLITS = ("development", "held_out")


def template(sha256, duration, split, reviewer, game=None):
    source = dict(sha256=sha256, duration_seconds=duration)
    return dict(schema_version=1, artifact_type="recording-review",
                source_video_identity=identity_claim(source), split=split,
                reviewer=reviewer, game=game, reviewed=[], events=[])


def bounds(row, low, high):
    start, end = number(row["start_seconds"]), number(row["end_seconds"])
    if not low <= start < end <= high:
        raise ValueError("Invalid review interval")
    return dict(start=start, end=end)


def validate(doc):
    source = doc["source_video_identity"]["claims"]
    duration = source["duration_seconds"]
    expected = template(source["sha256"], duration, doc["split"], doc["reviewer"], doc["game"])
    if (type(doc["schema_version"]) is not int or doc["split"] not in SPLITS
            or dict(doc, reviewed=[], events=[]) != expected
            or not isinstance(doc["reviewed"], list) or not isinstance(doc["events"], list)):
        raise ValueError("Invalid recording review")
    nonempty_text(doc["reviewer"], "reviewer")
    if doc["game"] is not None:
        nonempty_text(doc["game"], "game")
    spans = _interval_union([bounds(r, 0, duration) for r in doc["reviewed"]])
    ids = set()
    for event in doc["events"]:
        for key in ("event_id", "description"):
            nonempty_text(event[key], key)
        if event["event_id"] in ids or event["certainty"] not in ("certain", "uncertain"):
            raise ValueError("Duplicate ID or invalid certainty")
        ids.add(event["event_id"])
        if type(event["rating"]) is not int or not 1 <= event["rating"] <= 5:
            raise ValueError("Expected integer rating 1-5")
        span = bounds(event, 0, duration)
        a, b = span["start"], span["end"]
        if not any(r["start"] <= a and b <= r["end"] for r in spans):
            raise ValueError("Event outside reviewed time")
        if event.get("peak_seconds") is not None and not a <= number(event["peak_seconds"]) <= b:
            raise ValueError("Peak outside event")
        for name in ("setup", "action", "payoff"):
            if event.get(name) is not None:
                bounds(event[name], a, b)
    return dict(reviewed_seconds=sum(r["end"]-r["start"] for r in spans),
                complete=spans == [dict(start=0, end=duration)], events=len(ids))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("template")
    create.add_argument("output", type=Path)
    create.add_argument("--sha256", required=True)
    create.add_argument("--duration", type=float, required=True)
    create.add_argument("--split", choices=SPLITS, required=True)
    create.add_argument("--reviewer", required=True)
    create.add_argument("--game")
    commands.add_parser("validate").add_argument("document", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "template":
            doc = template(args.sha256, args.duration, args.split, args.reviewer, args.game)
            validate(doc)
            publish(doc, args.output, [])
        else:
            print(validate(read_json(args.document)))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
