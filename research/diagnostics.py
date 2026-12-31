"""Sensitivity of kinematic event/slide estimates and localization of rotation outliers."""

import argparse
from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, generate
from motion_forge.catalog import search
from motion_forge.kinematics import runs
from motion_forge.metrics import body_diagnostics, infer_contacts, support_metrics

from .corpus import CACHE, MARKERS, measured, write_rows


def profile(c, action, take, role):
    xyz, world = c.fk()
    result = dict(action=action, take=take, role=role, **body_diagnostics(c, xyz, world))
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
