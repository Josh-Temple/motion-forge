"""Pick up, carry, then stop without relaxing the grip. No measured inputs."""

import argparse
import json
from pathlib import Path

import numpy as np

from motion_forge import save
from motion_forge.authoring import SUPPORTS, generate, orientation
from motion_forge.kinematics import Limb, solve_two_bone
from motion_forge.metrics import norm, quality, transition
from motion_forge.render import timed_board, video
from motion_forge.rotation import mix
from motion_forge.support import stabilize
from motion_forge.timeline import join, match_overlap, retime, smooth, stride

WIDTH = 0.432  # virtual grip spacing, metres


def hold(c, centre, weight):
    """Target a level, world-aligned pair of wrist points, blending in before pickup."""
    for sign, side in ((1, "Left"), (-1, "Right")):
        reach = solve_two_bone(
            c,
            Limb(side + "Arm", side + "ForeArm", side + "Hand"),
            centre + [sign * WIDTH / 2, 0, 0],
            pole=[sign * 0.48, -1, -0.67],
            tip_world=orientation(0, -90),
        )
        c = c.edited(f"hold {side} width={WIDTH}", local=mix(c.local, reach.local, weight[:, None]))
    return c


def wrists(c):
    return c.fk()[0][:, [c.rig.index(s + "Hand") for s in ("Left", "Right")]]


def measure(c, windows):
    hands = wrists(c)[round(c.fps) :]
    error = norm(hands[:, 0] - hands[:, 1] - [WIDTH, 0, 0])
    return dict(
        **quality(c),
        max_grip_error_m=float(error.max()),
        joins=[transition(c, *w) for w in windows],
    )


def build():
    lift, carry = generate("pickup"), generate("carry")
    first = join(lift, carry, 0.5)
    w1 = (len(lift) - 30, len(lift))
    moving = stabilize(first, SUPPORTS, window=w1)
    walk = stride(retime(generate("walk_stop"), speed=0.79), 0.86)
    stop = stabilize(walk, SUPPORTS)
    t = np.arange(len(stop)) / stop.fps
    centre = stop.root + [0.0, 0.143, 0.4]
    centre[:, 0] -= 0.34 * stop.root[:, 0]
    centre[:, 1] += 0.007 * np.sin(11 * t)
    stop = hold(stop, centre, np.ones_like(t))
    choice = match_overlap(moving, stop, 0.4, head=0.8, tail=0.5)
    end = len(moving) - choice["tail_frames"]
    start = choice["head_frames"]
    w2 = (end - choice["overlap_frames"], end)
    # Same timing and trims. Plain interpolation releases the load when the arms swing.
    base = join(first.crop(0, end), walk.crop(start, len(walk)), 0.4)
    connected = join(moving.crop(0, end), stop.crop(start, len(stop)), 0.4)
    corrected = stabilize(connected, SUPPORTS, window=w2)
    # Local rotations blended independently can change inter-wrist distance.
    t = np.arange(len(corrected)) / corrected.fps
    result = hold(corrected, wrists(corrected).mean(axis=1), smooth((t - 0.72) / 0.28))
    result.meta["virtual_grip"] = {"from_s": 1.0, "span_m": WIDTH, "axis": "+X"}
    report = dict(
        match=choice,
        baseline=measure(base, [w1, w2]),
        before_final_grip=measure(corrected, [w1, w2]),
        final=measure(result, [w1, w2]),
    )
    return base, result, report


def comparison(base, result):
    return timed_board([base, result], cell=(528, 304), human=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, default=Path(".local/sequence"))
    p.add_argument("--video", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    base, result, report = build()
    save(result, args.output / "sequence.bvh")
    save(result, args.output / "sequence.json")
    if args.video:
        video(comparison(base, result), args.output / "sequence.mp4")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
