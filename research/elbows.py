"""Exploratory running-arm settings after the additional 19 trial comparison."""

import argparse
from pathlib import Path

import numpy as np

from motion_forge.authoring import Tuning, generate
from motion_forge.metrics import braking, norm, quality
from motion_forge.render import timed_board, video
from motion_forge.rotation import angle, inv, mul

from .corpus import write_rows


def arm_score(delta, lag):
    return generate("run_brake", tuning=Tuning(run_elbow_delta=delta, run_elbow_lag=lag))


def probes():
    for delta, lag in [(x, 0) for x in [0, 12, 24, 32, 36, 40, 44]] + [
        (40, x) for x in [0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.14]
    ]:
        c = arm_score(delta, lag)
        baseline = quality(c)
        cue = braking(c)
        arms = [c.rig.index(side + "ForeArm") for side in ("Left", "Right")]
        hands = [c.rig.index(side + "Hand") for side in ("Left", "Right")]
        q = c.local[:, arms]
        p = c.fk()[0][:, hands]
        yield dict(
            delta_deg=delta,
            lag_s=lag,
            elbow_p05_deg=cue["elbow_p05_deg"],
            elbow_p95_deg=cue["elbow_p95_deg"],
            arm_elbow_corr=cue["arm_elbow_corr"],
            wrist_height_p95_m=cue["wrist_height_p95_m"],
            opposite_corr=cue["opposite_corr"],
            elbow_step_deg=float(np.rad2deg(angle(mul(inv(q[:-1]), q[1:]))).max()),
            wrist_speed_max_m_s=float(norm(np.diff(p, axis=0)).max() * c.fps),
            wrist_velocity_change_max_m_s=float(norm(np.diff(p, n=2, axis=0)).max() * c.fps),
            angle_step_max_deg=baseline["angle_step_max_deg"],
            slide_mean_m_s=baseline["slide_mean_m_s"],
        )


def comparison():
    return timed_board([arm_score(0, 0), arm_score(40, 0), arm_score(40, 0.10)], human=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", type=Path)
    args = p.parse_args()
    write_rows(Path("reports/elbows.csv"), list(probes()))
    if args.video:
        video(comparison(), args.video)
