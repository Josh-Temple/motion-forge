"""Sensitivity of kinematic event/slide estimates and localization of rotation outliers."""

import argparse
from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, generate
from motion_forge.catalog import search
from motion_forge.kinematics import runs
from motion_forge.metrics import body_steps, infer_contacts, norm, support_metrics
from motion_forge.rotation import inv, rotate

from .corpus import CACHE, MARKERS, measured, write_rows


def profile(c, action, take, role):
    xyz, world = c.fk()
    tracked, steps = body_steps(c.rig, world)
    i, j = np.unravel_index(steps.argmax(), steps.shape)
    # A sparse direction reversal can be invisible in endpoint-only comparisons.
    names = [c.rig.names[k] for k in tracked]
    clean = [k for k, name in enumerate(names) if not name.endswith(("Hand", "ToeBase"))]
    wrists, shoulders = (
        xyz[:, [c.rig.index(side + part) for side in ("Left", "Right")]] for part in ("Hand", "Arm")
    )
    relative = rotate(inv(world[:, 0, None]), wrists - shoulders)
    result = dict(
        action=action,
        take=take,
        role=role,
        peak_body_joint=names[j],
        peak_body_frame=int(i + 1),
        peak_body_deg_s=float(steps.max() * c.fps),
        peak_excluding_hand_toe_deg_s=float(steps[:, clean].max() * c.fps),
        p99_body_deg_s=float(np.percentile(steps, 99) * c.fps),
        root_x_range_m=float(np.ptp(c.root[:, 0])),
        root_path_per_s=float(norm(np.diff(c.root[:, [0, 2]], axis=0)).sum() / c.duration),
        wrist_forward_sd_m=float(np.mean(np.std(relative[:, :, 2], axis=0))),
    )
    for mm in (20, 35, 50):
        est = infer_contacts(c, MARKERS, clearance=mm / 1000)
        support = support_metrics(est, xyz)
        gaps = runs(~np.any(list(est.contacts.values()), axis=0))
        longest = max((b - a for a, b in gaps if a and b < len(c)), default=0)
        result[f"pairs_{mm}"] = support["support_pairs"]
        result[f"slide_{mm}_m_s"] = support["slide_mean_m_s"]
        result[f"air_{mm}_s"] = float(longest / c.fps)
        # Only an authored score supplies planned positives and negatives.
        extra = missed = None
        if role in ("block", "final"):
            a, b = (np.stack([clip.contacts[m] for m in MARKERS]) for clip in [est, c])
            extra, missed = int((a & ~b).sum()), int((b & ~a).sum())
        result[f"extra_{mm}"] = extra
        result[f"missed_{mm}"] = missed
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=CACHE)
    args = p.parse_args()
    rows = [profile(measured(r, args.cache), r["action"], r["take"], r["role"]) for r in search()]
    for action in ACTIONS:
        for stage in ("block", "final"):
            rows.append(profile(generate(action, stage=stage), action, "", stage))
    write_rows(Path("reports/diagnostics.csv"), rows)


if __name__ == "__main__":
    main()
