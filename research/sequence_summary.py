"""Compare the same ordered, authored action pairs within each sampling rate."""

import argparse
import csv
from itertools import permutations
from pathlib import Path
from statistics import median

from motion_forge.authoring import ACTIONS

PAIRS = tuple(permutations(ACTIONS, 2))


def read_trials(path):
    with path.open(encoding="utf-8", newline="") as stream:
        trials = list(csv.DictReader(stream))
    rates = {int(row["fps"]) for row in trials}
    if len(rates) != 1:
        raise ValueError(f"expected one sampling rate per input: {path}")
    groups = {key: [] for key in PAIRS}
    for row in trials:
        pair = (row["left"], row["right"])
        if pair not in groups:
            raise ValueError(f"unknown or repeated action in pair: {pair}")
        groups[pair].append(row)
    rows = []
    fps = rates.pop()
    for (left, right), group in groups.items():
        selected = [row for row in group if row["chosen"] == "True"]
        if (
            not group
            or len(selected) != 1
            or [int(row["trial"]) for row in group] != list(range(len(group)))
            or any(row["selected"] != selected[0]["trial"] for row in group)
        ):
            raise ValueError(f"incomplete trial data: {left} to {right}")
        base, chosen = group[0], selected[0]
        if chosen["rejected"] or chosen["baseline_m_s"] != base["peak_m_s"]:
            raise ValueError(f"inconsistent decision: {left} to {right}")
        rows.append(
            dict(
                fps=fps,
                left=left,
                right=right,
                trials=len(group),
                selected=int(chosen["trial"]),
                overlap=int(chosen["overlap"]),
                travel=chosen["travel"],
                heel=bool(int(chosen["leveled_samples"])),
                initial_warnings=base["warnings"],
                final_warnings=chosen["warnings"],
                initial_peak_m_s=float(base["peak_m_s"]),
                final_peak_m_s=float(chosen["peak_m_s"]),
                initial_float_m=float(base["float_m"]),
                final_float_m=float(chosen["float_m"]),
                slide_m_s=float(chosen["slide_m_s"]),
                floor_m=float(chosen["floor_m"]),
                flags=chosen["flags"],
            )
        )
    return rows


def describe(rows, reference):
    def diff(*keys):
        return sum(
            any(r[k] != ref[k] for k in keys) for r, ref in zip(rows, reference, strict=True)
        )

    def outcomes(prefix):
        return dict(
            warnings=sum(bool(r[prefix + "_warnings"]) for r in rows),
            float_count=sum(r[prefix + "_float_m"] > 0.0001 for r in rows),
            median_peak=median(r[prefix + "_peak_m_s"] for r in rows),
            worst_peak=max(r[prefix + "_peak_m_s"] for r in rows),
        )

    return dict(
        fps=rows[0]["fps"],
        trials=sum(r["trials"] for r in rows),
        modified=sum(r["selected"] != 0 for r in rows),
        initial=outcomes("initial"),
        final=outcomes("final"),
        max_slide=max(r["slide_m_s"] for r in rows),
        max_floor=max(r["floor_m"] for r in rows),
        other_travel=diff("travel"),
        other_method=diff("travel", "heel"),
        other_overlap_or_method=sum(
            row["travel"] != ref["travel"]
            or row["heel"] != ref["heel"]
            or row["overlap"] * ref["fps"] != ref["overlap"] * row["fps"]
            for row, ref in zip(rows, reference, strict=True)
        ),
    )


def summarize(paths, output):
    groups = sorted((read_trials(p) for p in paths), key=lambda group: group[0]["fps"])
    if [group[0]["fps"] for group in groups] != [30, 60, 120]:
        raise ValueError("provide the 30, 60 and 120 fps screens")
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(groups[0][0]), lineterminator="\n")
        writer.writeheader()
        for rows in groups:
            writer.writerows(rows)
            print(describe(rows, groups[1]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path, nargs=3)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    summarize(args.trials, args.output)
