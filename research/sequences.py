"""Reproduce the pre-registered ordered-pair screen for authored motion plans."""

import argparse
import csv
from itertools import permutations
from pathlib import Path

from motion_forge.authoring import ACTIONS, generate
from motion_forge.composition import _assemble
from motion_forge.recipe import parse


def run(fps=60):
    clips = {name: generate(name, fps=fps) for name in ACTIONS}
    for left, right in permutations(ACTIONS, 2):
        plan = parse(left + "→" + right, fps=fps)
        _, audit = _assemble(plan, [clips[left], clips[right]])
        d = audit["decisions"][0]
        baseline = d["trials"][0]
        row = dict(
            left=left,
            right=right,
            fps=fps,
            selected=d["selected"],
            flags="|".join(audit["warnings"]),
        )
        for i, r in enumerate(d["trials"]):
            metrics = r["metrics"]
            local = metrics["local"]
            yield dict(
                **row,
                trial=i,
                travel=r["travel"],
                leveled_samples=(r["heel_level"] or {}).get("joint_samples", 0),
                leveled_deg=(r["heel_level"] or {}).get("peak_deg", 0),
                short_swings=len(r["short_swings"]),
                distance_m=metrics["whole"]["root_planar_path_m"],
                chosen=i == d["selected"],
                overlap=r["overlap_frames"],
                frames=metrics["frames"],
                rejected="|".join(r["rejected"]),
                warnings="|".join(r["warnings"]),
                peak_m_s=local["velocity_change_max_m_s"],
                baseline_m_s=baseline["metrics"]["local"]["velocity_change_max_m_s"],
                joint=local["velocity_change_joint"],
                angle_deg=local["angle_step_max_deg"],
                root_m_s2=local["root_accel_peak_m_s2"],
                support_pairs=local["support_pairs"],
                slide_m_s=local["slide_mean_m_s"],
                float_m=local["float_max_m"],
                floor_m=metrics["whole"]["sole_penetration_max_m"],
                source_m_s=d["source_peaks"]["velocity_change_max_m_s"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int, default=60)
    args = parser.parse_args()
    rows = run(args.fps)
    first = next(rows)
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(first), lineterminator="\n")
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(rows)
