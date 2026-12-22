"""10F.1 offline heuristic boundaries. No media access."""
import argparse
from itertools import combinations
from pathlib import Path

from adaptive_evidence import index_bins
from adaptive_ranking import build
from highlight_evaluation import digest, publish
from multimodal_timeline import number, read_json
from source_identity import canonical
from windows import build_candidate_windows, temporal_overlap

DEFAULTS = dict(minimum=8, maximum=25, lookback=15, lookahead=10,
                audio_factor=1.0, motion_factor=1.0, quiet=2)


def side(ticks, active, cuts, quiet, fixed):
    run = 0
    for t in ticks:
        if active(t) is None:
            return dict(target=fixed, reason="fixed: missing activity")
        run = 0 if active(t) else run + 1
        if run == quiet:
            start = min(t, t - ticks.step*(quiet-1))
            end = start + quiet
            midpoint = (start+end)/2
            nearby = [s for s in cuts if start <= s < end]
            target = min(nearby, key=lambda s: (abs(s-midpoint), s)) if nearby else midpoint
            return dict(target=target, quiet_span=[start, end],
                        reason="quiet + scene" if nearby else "quiet midpoint")
    return dict(target=fixed, reason="fixed: no qualifying quiet run")


def propose(anchor, duration, audio, motion, cuts, medians, **options):
    cfg = dict(DEFAULTS, **options)
    if (options.keys() - DEFAULTS.keys() or type(anchor) is not int or not 0 <= anchor < duration
            or any(type(cfg[k]) is not int or cfg[k] < 1 for k in
                   ("minimum", "maximum", "lookback", "lookahead", "quiet"))
            or cfg["minimum"] > cfg["maximum"]
            or any(number(cfg[k]) < 0 for k in ("audio_factor", "motion_factor"))):
        raise ValueError("Invalid anchor or boundary configuration")
    fixed, = build_candidate_windows([dict(second=anchor)], duration)
    lo, hi = max(0, anchor-cfg["lookback"]), min(duration, anchor+cfg["lookahead"])
    if hi-lo < cfg["minimum"]:
        return dict(original=fixed, proposed=None, status="infeasible",
                    reason="Recording and search bounds cannot fit minimum duration")

    def active(t):
        if (audio is None or motion is None or t not in audio or t not in motion
                or medians["audio"] is None or medians["motion"] is None):
            return None
        return (audio[t] > medians["audio"]*cfg["audio_factor"]
                or motion[t] > medians["motion"]*cfg["motion_factor"])

    if active(anchor):
        left = side(range(anchor-1, lo-1, -1), active, cuts, cfg["quiet"], fixed["start"])
        right = side(range(anchor+1, int(hi)), active, cuts, cfg["quiet"], fixed["end"])
    else:
        reason = "fixed: missing anchor activity" if active(anchor) is None else "fixed: quiet anchor"
        left, right = [dict(target=fixed[k], reason=reason) for k in ("start", "end")]

    # Project onto feasible durations, retaining the anchor bin and start when possible.
    a, b = max(lo, left["target"]), min(hi, right["target"])
    length = min(cfg["maximum"], max(cfg["minimum"], b-a))
    start = max(lo, min(a, hi-length))
    end = min(hi, max(start+length, min(anchor+1, hi)))
    start = max(lo, end-length)
    for decision, actual in ((left, start), (right, end)):
        if abs(actual-decision["target"]) > 1e-9:
            decision["reason"] += " (adjusted for limits)"
    regions = None
    if active(anchor):
        first, last = anchor, anchor
        while first > start and active(first-1):
            first -= 1
        while last+1 < end and active(last+1):
            last += 1
        x, y = max(start, first), min(end, last+1)
        regions = dict(setup=[start, x], action=[x, y], payoff=[y, end])
    return dict(original=fixed, proposed=dict(start=start, end=end, duration=end-start),
                status="fallback" if any("fixed" in d["reason"] for d in (left, right)) else "heuristic",
                start_decision=left, end_decision=right, heuristic_regions=regions,
                context_delta=dict(before=fixed["start"]-start, after=end-fixed["end"]))


def plan(discovery, dense, evidence, semantics, ranking, **options):
    replay = build(discovery, dense, evidence, semantics, weights=ranking["weights"],
                   top_five="top_five_seconds" in ranking)
    if canonical(replay) != canonical(ranking):
        raise ValueError("Ranking mismatch")
    duration = ranking["source_video"]["duration_seconds"]
    full = dense["full_observations"]
    audio = index_bins(full["audio"]["amplitude_rows"], "volume", duration)
    motion = index_bins(dense["motion_rows"], "score", duration)
    cuts = [s["time"] for s in full["scene_changes"]["data"]]
    medians = evidence["recording_medians"]
    rows = [dict(id=r["id"], second=r["second"], rank=i, score=r["score"],
                 **propose(r["second"], duration, audio, motion, cuts, medians, **options))
            for i, r in enumerate(ranking["ranked"], 1)]
    overlaps = []
    for a, b in combinations(rows, 2):
        for key in ("original", "proposed"):
            if a[key] and b[key]:
                seconds = temporal_overlap(a[key], b[key])
                if seconds:
                    overlaps.append(dict(anchors=[a["second"], b["second"]], variant=key, seconds=seconds))
    return dict(schema_version=1, artifact_type="adaptive-boundaries", source_video=ranking["source_video"],
                config=dict(DEFAULTS, **options), medians=medians, ranking_sha256=digest(ranking),
                candidates=rows, overlaps=overlaps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs=5, type=Path, help="discovery dense evidence semantics ranking")
    parser.add_argument("--output", required=True, type=Path)
    for key, value in DEFAULTS.items():
        parser.add_argument("--"+key.replace("_", "-"), type=type(value), default=value)
    args = parser.parse_args()
    try:
        report = plan(*(read_json(p) for p in args.inputs), **{k: vars(args)[k] for k in DEFAULTS})
        publish(report, args.output, args.inputs)
    except (ValueError, TypeError, OSError, KeyError) as exc:
        parser.error(str(exc))
