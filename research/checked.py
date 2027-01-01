"""Evaluate the fixed post-join checks on original pairs and additional combinations."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.joining import checked_match, joined
from motion_forge.render import VIEWS, Board, Wire, video, wire
from motion_forge.rigging import place
from motion_forge.timeline import sample

from .corpus import write_rows
from .edits import PAIRS

ADDITIONAL = [
    ("notice_turn", "sidestep"),
    ("walk_stop", "jump_land"),
    ("jump_land", "walk_stop"),
    ("sidestep", "run_brake"),
    ("weary", "sit_rise"),
]
RETEST = [
    ("run_brake", "notice_turn"),
    ("pickup", "sit_rise"),
    ("walk_stop", "weary"),
    ("sidestep", "walk_stop"),
    ("jump_land", "sidestep"),
]
LOCAL = (
    "velocity_change_max_m_s",
    "angle_step_max_deg",
    "root_accel_peak_m_s2",
    "support_pairs",
    "slide_mean_m_s",
    "float_max_m",
)
WHOLE = (
    "velocity_change_max_m_s",
    "angle_step_max_deg",
    "root_accel_peak_m_s2",
    "sole_penetration_max_m",
)


def rows():
    library = {name: generate(name) for name in ACTIONS}
    for group, pairs in (("initial", PAIRS), ("additional", ADDITIONAL), ("retest", RETEST)):
        for first, second in pairs:
            a, b = library[first], library[second]
            for n in (2, 9, 18, 30, 45):
                r = checked_match(a, b, n / a.fps, head=0.8, supports=SUPPORTS)
                row = dict(
                    group=group,
                    first=first,
                    second=second,
                    overlap=n,
                    proposed_frames=r["proposal"]["head_frames"],
                    selected_frames=r["head_frames"],
                    status=r["status"],
                    rejected="|".join(r["rejected"]),
                    baseline_warnings="|".join(r["baseline_warnings"]),
                    **{"source_" + k: v for k, v in r["source_peaks"].items()},
                )
                for method in ("baseline", "candidate"):
                    metrics = r[method]
                    for area, fields in (("local", LOCAL), ("whole", WHOLE)):
                        for key in fields:
                            row[f"{method}_{area}_{key}"] = metrics[area][key] if metrics else None
                yield row


def comparison():
    """Two hard-cut pairs at real speed. Identical world framing within each pair."""
    columns = [[], []]
    for first, second in (("pickup", "carry"), ("stumble", "weary")):
        a, b = generate(first), generate(second)
        check = checked_match(a, b, 0.5, head=0.8, supports=SUPPORTS)
        n = check["overlap_frames"]
        # Recenter the shared reference once per pair, before registration.
        origin = a.root[0, [0, 2]] - a.root[len(a) - n, [0, 2]]
        a = place(a, origin=origin)
        start = len(a) - n - 36
        times = start / a.fps + np.arange(60) / 30
        for col, skip in enumerate((0, check["proposal"]["head_frames"])):
            out = joined(a, b.crop(skip, len(b)), 0.5, supports=SUPPORTS)
            columns[col].append(wire(sample(out, times, 30), human=True))

    def sequence(parts):
        return Wire(
            np.concatenate([part.points for part in parts]), parts[0].edges, parts[0].colors
        )

    return Board([sequence(col) for col in columns], tuple(VIEWS), cell=(440, 254), fps=30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    if args.video:
        video(comparison(), args.video)
    report = list(rows())
    write_rows(Path("reports/checked.csv"), report)
    print(Counter((r["group"], r["status"]) for r in report))
