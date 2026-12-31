"""Phase-offset contact schedules for arbitrary lists of two-link legs.

The example rigs are reduced kinematic mechanisms. They do not approximate a
particular species' anatomy, dynamics, joint stops, or actuator requirements.
"""

from dataclasses import dataclass

import numpy as np

from .kinematics import Limb, solve_two_bone
from .model import Clip, Rig
from .rotation import axis_angle
from .timeline import smooth


@dataclass(frozen=True)
class Stepper:
    limb: Limb
    phase: float
    anchor: tuple[float, float, float]


def step_cycle(clip, legs, *, period, duty, distance, clearance):
    """Stamp +Z footprints over a clip whose root travels distance per period.

    Anchors are world positions at the centre of stance for a root at Z=0.
    Limbs can be attached to any branch; the solver saturates if out of reach.
    """
    if not (period > 0 and 0.0 < duty < 1 and clearance >= 0 and legs):
        raise ValueError("invalid cycle")
    if len({leg.limb.tip for leg in legs}) != len(legs):
        raise ValueError("tip names must be unique")
    contacts = dict(clip.contacts)
    clock = np.arange(len(clip)) / (period * clip.fps)
    for leg in legs:
        turns = clock + leg.phase
        index = np.floor(turns)
        u = turns - index
        swing = np.clip((u - duty) / (1 - duty), 0, 1)
        target = np.broadcast_to(leg.anchor, (len(clip), 3)).astype(float)
        target[:, 2] += distance * (index - leg.phase + 0.5 * duty + smooth(swing))
        target[:, 1] += clearance * np.sin(np.pi * swing) ** 2
        clip = solve_two_bone(clip, leg.limb, target)
        contacts[leg.limb.tip] = u <= duty
    return clip.edited(
        f"step cycle T={period} duty={duty}",
        contacts=contacts,
        meta={**clip.meta, "contacts": "designed cycle"},
    )


def example(pairs=3, *, fps=60.0, lags=None, duty=0.59, cycles=3):
    """Four-legged diagonal gait or six-legged alternating tripod."""
    if pairs not in (2, 3) or not 1 <= fps <= 480:
        raise ValueError("choose two or three leg pairs, fps in [1,480]")
    if type(cycles) is not int or not 1 <= cycles <= 100:
        raise ValueError("choose an integer cycle count from 1 to 100")
    # Supplied lags are in turns following the left foreleg, left limbs first.
    if lags is not None:
        lags = np.asarray(lags, dtype=float)
        if (
            lags.shape != (2 * pairs,)
            or not np.isfinite(lags).all()
            or lags[0] != 0
            or np.any(lags < 0)
            or np.any(lags >= 1)
        ):
            raise ValueError("expected one lag in [0,1) per leg, starting with 0")
    insect = pairs == 3
    names = ["Body", "Head", "Tail"]
    parents = [-1, 0, 0]
    height = 0.146 if insect else 0.49
    reach = 0.2 if insect else 0.28
    offsets = [[0, 0, 0], [0, 0.045 if insect else 0.155, 0.426], [0, 0.025, -0.42]]
    ends = []
    legs = []
    for row, z in enumerate(np.linspace(0.262, -0.262, pairs)):
        for sign, side in [(1, "Left"), (-1, "Right")]:
            prefix = f"{side}{row}"
            root = len(names)
            names.extend([prefix + "Base", prefix + "Hinge", prefix + "Tip"])
            parents.extend([0, root, root + 1])
            offsets.extend([[0.089 * sign, 0, z], [0, -reach, 0], [0, -reach, 0]])
            ends.append(names[-1])
            pole = (sign * 0.4, 1, 0) if insect else (0, 0, -1 if not row else 1)
            leg = Limb(*names[-3:], pole)
            phase = 0.5 * ((row + int(sign == 1)) % 2)
            if lags is not None:
                phase = float((0.5 - lags[row + (pairs if sign < 0 else 0)]) % 1.0)
            legs.append(Stepper(leg, phase, (sign * (0.372 if insect else 0.098), 0, z)))
    rig = Rig(names, parents, offsets, ends=ends)
    period = 0.8
    travel = 0.32 if insect else 0.6
    c = Clip.still(rig, round(fps * period * cycles) + 1, fps)
    turns = np.arange(len(c)) / fps / period
    c.translations[:, 0, 1] = height + 0.012 * np.sin(4 * np.pi * turns)
    c.translations[:, 0, 2] = travel * turns
    c.local[:, 0] = axis_angle([0, 1, 0], 0.047 * np.sin(2 * np.pi * turns))
    c.sources = [{"id": f"motion-forge/1/{2 * pairs}-leg-demo", "kind": "procedural"}]
    if lags is not None:
        c.meta["leg_lags_turns_left_then_right"] = lags.tolist()
    return step_cycle(c, legs, period=period, duty=duty, distance=travel, clearance=0.071)
