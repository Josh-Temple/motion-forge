"""One-factor checks on the authored score. No measured trajectories are read."""

from dataclasses import replace
from pathlib import Path

import numpy as np

from motion_forge.authoring import Tuning, generate
from motion_forge.metrics import (
    human_features,
    infer_contacts,
    norm,
    point_segment_distance,
    quality,
)
from motion_forge.rotation import inv, rotate

from .corpus import MARKERS, write_rows

PREVIOUS = Tuning(
    walk_swing=18,
    weary_swing=14,
    run_lift=0.63,
    turn_delay=0,
    landing_depth=0.224,
    trip_pitch=53,
)
PROPOSAL = Tuning(
    walk_swing=8,
    weary_swing=6,
    run_lift=0.48,
    turn_delay=0.12,
    landing_depth=0.17,
    trip_pitch=74,
)
GRID = {
    "walk_stop": ("walk_swing", [18, 14, 10, 8, 6]),
    "weary": ("weary_swing", [14, 10, 8, 6, 4]),
    "run_brake": ("run_lift", [0.63, 0.55, 0.48, 0.41, 0.35]),
    "jump_land": ("landing_depth", [0.224, 0.19, 0.17, 0.15, 0.13]),
    "notice_turn": ("turn_delay", [0, 0.06, 0.12, 0.18, 0.24]),
    "stumble": ("trip_pitch", [53, 60, 67, 74, 81]),
}


def measure(c):
    p, q = c.fk()
    inferred = infer_contacts(c, MARKERS)
    human = human_features(inferred)
    m = quality(c)
    wrists = []
    distances = []
    for side in ("Left", "Right"):

        def pt(name, side=side):
            return p[:, c.rig.index(side + name)]

        reach = rotate(inv(q[:, 0]), pt("Hand") - pt("Arm"))
        wrists.append(reach[:, 2].std())
        for hand in ("Hand", "Hand__end"):
            for start, end in (("UpLeg", "Leg"), ("Leg", "Foot")):
                distances.append(point_segment_distance(pt(hand), pt(start), pt(end)))
    return dict(
        wrist_forward_sd_m=float(np.mean(wrists)),
        knee_max_deg=human["knee_max_deg"],
        estimated_landing_drop_m=human["post_contact_drop_m"],
        head_lead_s=human["shoulder_peak_s"] - human["head_peak_s"],
        trunk_tilt_p95_deg=human["trunk_tilt_p95_deg"],
        peak_angle_deg=m["angle_step_max_deg"],
        root_accel_peak_m_s2=m["root_accel_peak_m_s2"],
        planned_slide_m_s=m["slide_mean_m_s"],
        inferred_slide_m_s=quality(inferred)["slide_mean_m_s"],
        hand_leg_min_m=float(np.min(distances)),
        max_velocity_change_m_s=float(norm(np.diff(p, n=2, axis=0)).max() * c.fps),
    )


def run():
    results = []
    for action, (name, values) in GRID.items():
        for value in values:
            tune = replace(PREVIOUS, **{name: value})
            c = generate(action, tuning=tune)
            results.append(
                dict(
                    action=action,
                    parameter=name,
                    value=value,
                    paired_candidate=int(getattr(PROPOSAL, name) == value),
                    selected=int(getattr(Tuning(), name) == value),
                    **measure(c),
                )
            )
    return results


if __name__ == "__main__":
    write_rows(Path("reports/calibration.csv"), run())
