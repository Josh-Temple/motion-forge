"""Compare speed/stride edits on the authored sources at six delivery rates."""

from itertools import product
from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS
from motion_forge.composition import _author, compose
from motion_forge.metrics import norm, quality
from motion_forge.recipe import parse

from .corpus import write_rows

SETTINGS = (
    (1, 1),
    (0.8, 1),
    (1.2, 1),
    (2, 1),
    (0.25, 1),
    (1, 0.85),
    (1, 1.15),
    (1, 1.5),
    (1, 0.5),
    (1.2, 1.15),
    (0.8, 0.85),
)
RATES = (24, 30, 60, 120, 25, 48)


def trial(action, fps, speed, stride):
    plan = parse(action, fps=fps)
    step = plan["steps"][0]
    step.update(speed=speed, stride=stride)
    first = _author(step, fps)
    before = quality(first)
    out, audit = compose(plan, max_step_deg=30)
    after = audit["quality"]
    for key in first.contacts:
        np.testing.assert_array_equal(first.contacts[key], out.contacts[key])
    distance = float(norm(first.fk()[0] - out.fk()[0]).max())
    checks = audit["edited_supports"]
    return dict(
        fps=fps,
        action=action,
        speed=speed,
        stride=stride,
        frames=len(out),
        heel="accepted" if checks and checks[0]["accepted"] else ("rejected" if checks else ""),
        before_float_mm=1000 * before["float_max_m"],
        final_float_mm=1000 * after["float_max_m"],
        max_move_mm=1000 * distance,
        before_angle_deg=before["angle_step_max_deg"],
        final_angle_deg=after["angle_step_max_deg"],
        delta_root_accel_m_s2=after["root_accel_peak_m_s2"] - before["root_accel_peak_m_s2"],
        slide_mm_s=1000 * after["slide_mean_m_s"],
        floor_mm=1000 * audit["sole_penetration_max_m"],
        warnings="|".join(audit["warnings"]),
    )


def screen():
    for rate in RATES:
        for action, settings in product(ACTIONS, SETTINGS):
            yield trial(action, rate, *settings)
        print("checked", rate, "fps", flush=True)


if __name__ == "__main__":
    write_rows(Path("reports/sampling.csv"), list(screen()))
