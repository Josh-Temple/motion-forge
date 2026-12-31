"""Fixed-mask counterfactuals and overlap comparisons on original authored motions."""

from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, generate
from motion_forge.kinematics import Limb, plant
from motion_forge.metrics import norm, transition
from motion_forge.support import Support, stabilize
from motion_forge.timeline import join, stride

from .corpus import write_rows

SUPPORTS = [
    Support(
        Limb(s + "UpLeg", s + "Leg", s + "Foot"),
        s + "ToeBase",
        (s + "Heel", s + "ToeBase__end"),
    )
    for s in ("Left", "Right")
]

PAIRS = [
    ("walk_stop", "notice_turn"),
    ("run_brake", "jump_land"),
    ("pickup", "carry"),
    ("sit_rise", "walk_stop"),
    ("stumble", "weary"),
]


def variants(c, window=None):
    yield "input", c
    fixed = c
    for spec in SUPPORTS:
        fixed = plant(fixed, spec.limb, marker=spec.marker)
    yield "plant", fixed
    yield "stabilize", stabilize(c, SUPPORTS, window=window)


def evaluate(c, window=None):
    before = c.fk()[0]
    feet = [c.rig.index(name) for s in SUPPORTS for name in (s.marker, *s.sole)]
    for method, edited in variants(c, window):
        metrics = transition(edited, *(window or (0, len(c))))
        xyz = edited.fk()[0]
        yield dict(
            method=method,
            **metrics,
            whole_sole_penetration_max_m=float(max(0, -np.min(xyz[:, feet, 1]))),
            whole_max_joint_edit_m=float(norm(xyz - before).max()),
            whole_root_drop_m=float(np.max(c.root[:, 1] - edited.root[:, 1])),
            whole_velocity_change_max_m_s=float(norm(np.diff(xyz, n=2, axis=0)).max() * c.fps),
        )


def main():
    clips = {key: generate(key) for key in ACTIONS}
    masks, joins = [], []
    for action, c in clips.items():
        for task, base in [
            ("block", generate(action, stage="block")),
            ("stride_0.85", stride(c, 0.85)),
            ("stride_1.15", stride(c, 1.15)),
        ]:
            if task.startswith("stride") and np.ptp(c.root[:, [0, 2]], axis=0).max() < 0.6:
                continue
            for row in evaluate(base):
                masks.append(dict(action=action, task=task, **row))
    for first, second in PAIRS:
        a, b = clips[first], clips[second]
        for n in (2, 9, 18, 30, 45):
            base = join(a, b, n / a.fps)
            for row in evaluate(base, window=(len(a) - n, len(a))):
                joins.append(dict(first_action=first, second_action=second, overlap=n, **row))
    write_rows(Path("reports/edits.csv"), masks)
    write_rows(Path("reports/transitions.csv"), joins)
    print(f"{len(masks)} support comparisons, {len(joins)} transition comparisons")


if __name__ == "__main__":
    main()
