"""Blind paired review of cached adaptive boundaries. Only export reads video."""
import argparse
import json
import random
import subprocess
import tempfile
from pathlib import Path
from statistics import fmean

import clip_boundary_experiment as clips
from highlight_evaluation import digest, publish
from multimodal_timeline import number, read_json, source_metadata
from source_identity import canonical
from windows import build_candidate_windows

METRICS = ("setup", "action", "payoff", "pacing", "publishability")
FLAGS = ("missing_setup", "truncated_action", "missing_payoff", "unnecessary_downtime")
SIDES = ("A", "B")


def manifests(report, seed):
    source = source_metadata(report["source_video"])
    duration = source["duration_seconds"]
    if (report["artifact_type"] != "adaptive-boundaries" or report["schema_version"] != 1
            or not source.get("sha256") or not report["candidates"] or type(seed) is not int):
        raise ValueError("Expected source-bound 10F.1 report and integer seed")
    rng = random.Random(seed)
    rows = list(report["candidates"])
    rng.shuffle(rows)
    seen, identical, pairs, reviews = set(), [], [], []
    for row in rows:
        t = row["second"]
        if type(t) is not int or t in seen or row["id"] != f"{source['sha256']}:{t}":
            raise ValueError("Invalid candidate identity")
        seen.add(t)
        fixed, = build_candidate_windows([dict(second=t)], duration)
        alt = row["proposed"]
        if fixed != row["original"] or not alt:
            raise ValueError("Invalid baseline or infeasible proposal")
        a, b = number(alt["start"]), number(alt["end"])
        if not 0 <= a <= t < b <= duration or number(alt["duration"]) != b-a:
            raise ValueError("Invalid proposal bounds")
        if (a, b) == (fixed["start"], fixed["end"]):
            identical.append(row)
            continue
        pair = f"pair_{len(pairs)+1:02}"
        variants = ["fixed", "adaptive"]
        rng.shuffle(variants)
        pairs.append(dict(pair=pair, candidate_id=row["id"], second=t,
                          assignment=dict(zip(SIDES, variants)), fixed=fixed, adaptive=alt))
        reviews.append(dict(pair=pair, preference=None, comments=None, clips={
            s: dict(file=f"{pair}_{s}.mp4", ratings=dict.fromkeys(METRICS),
                    flags=dict.fromkeys(FLAGS)) for s in SIDES}))
    key = dict(schema_version=1, seed=seed, report_sha256=digest(report),
               source_video=source, identical=identical, pairs=pairs)
    return key, dict(schema_version=1, review_id=digest(key), pairs=reviews)


def distribution(values):
    return dict(n=len(values), mean=fmean(values) if values else None)


def summarize(key, review):
    if (review["review_id"] != digest(key) or review["schema_version"] != 1
            or len(review["pairs"]) != len(key["pairs"])):
        raise ValueError("Wrong review or incomplete pair list")
    votes = dict.fromkeys(("fixed", "adaptive", "tie", "uncertain"), 0)
    failures = {v: {flag: [] for flag in FLAGS} for v in ("fixed", "adaptive")}
    details = []
    for pair, answer in zip(key["pairs"], review["pairs"]):
        pref = answer["preference"]
        if (answer["pair"] != pair["pair"] or pref not in (*SIDES, "tie", "uncertain", None)
                or answer["comments"] is not None and not isinstance(answer["comments"], str)):
            raise ValueError("Invalid pair or response")
        vote = pair["assignment"].get(pref, pref)
        if vote is not None:
            votes[vote] += 1
        ratings = {}
        for side, variant in pair["assignment"].items():
            clip = answer["clips"][side]
            if (clip["file"] != f"{pair['pair']}_{side}.mp4"
                    or set(clip["ratings"]) != set(METRICS) or set(clip["flags"]) != set(FLAGS)):
                raise ValueError("Changed review structure")
            ratings[variant] = clip["ratings"]
            for value in clip["ratings"].values():
                if value is not None and (type(value) is not int or not 1 <= value <= 5):
                    raise ValueError("Ratings must be integers 1-5 or null")
            for flag, value in clip["flags"].items():
                if value is not None:
                    if type(value) is not bool:
                        raise ValueError("Flags must be boolean or null")
                    failures[variant][flag].append(value)
        differences = {m: ratings["adaptive"][m]-ratings["fixed"][m] for m in METRICS
                       if all(r[m] is not None for r in ratings.values())}
        details.append(dict(pair=pair["pair"], second=pair["second"], vote=vote,
                            differences=differences,
                            seconds=pair["adaptive"]["duration"]-pair["fixed"]["duration"]))
    return dict(eligible=len(details), identical=key["identical"], votes=votes,
                responses=sum(votes.values()), missing=len(details)-sum(votes.values()),
                paired={m: distribution([r["differences"][m] for r in details
                                         if m in r["differences"]]) for m in METRICS},
                failures={v: {k: dict(positive=sum(xs), **distribution(xs)) for k, xs in flags.items()}
                          for v, flags in failures.items()},
                duration_delta=distribution([r["seconds"] for r in details]), details=details)


def export(key, video, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Use a fresh clip directory")
    before = clips.stat_identity(video)
    clips.verify_video(video, key["source_video"])
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp)/"clips"
        folder.mkdir()
        for pair in key["pairs"]:
            for side, variant in pair["assignment"].items():
                window = pair[variant]
                target = folder/f"{pair['pair']}_{side}.mp4"
                clips.encode_clip(video.resolve(), target, window["start"], window["duration"])
        if clips.stat_identity(video) != before or destination.exists():
            raise ValueError("Source or destination changed")
        folder.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "summary", "export"):
        cmd = commands.add_parser(name)
        cmd.add_argument("report", type=Path)
        cmd.add_argument("folder", type=Path)
        if name == "prepare":
            cmd.add_argument("--seed", required=True, type=int)
        elif name == "export":
            cmd.add_argument("video", type=Path)
        else:
            cmd.add_argument("responses", type=Path)
    args = parser.parse_args()
    try:
        report = read_json(args.report)
        private = args.folder/"private_key.json"
        if args.command == "prepare":
            key, blank = manifests(report, args.seed)
            args.folder.mkdir()
            publish(key, private, [args.report])
            publish(blank, args.folder/"review.json", [args.report])
            print("Eligible:", len(key["pairs"]), "Identical:", len(key["identical"]))
            return
        key = read_json(private)
        if canonical(key) != canonical(manifests(report, key["seed"])[0]):
            raise ValueError("Key does not match boundary report")
        if args.command == "export":
            export(key, args.video, args.folder/"clips")
        else:
            print(json.dumps(summarize(key, read_json(args.responses)), indent=2))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
