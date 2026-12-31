"""File-boundary handoff example. A virtual robot, not a hardware controller."""

import argparse
import json
from pathlib import Path

import numpy as np

from motion_forge import Rig, save, save_rig
from motion_forge.authoring import generate, mannequin
from motion_forge.kinematics import Limb, plant
from motion_forge.metrics import quality
from motion_forge.rigging import retarget


def robot():
    """Different names, link lengths and reference proportions."""
    src = mannequin()
    names = []
    mapping = {}
    offsets = src.offsets * 0.8
    for i, k in enumerate(src.names):
        name = "base_link" if k == "Hips" else k.replace("Left", "L_").replace("Right", "R_")
        names.append(name)
        if k not in src.ends:
            mapping[k] = name
        if k.endswith("UpLeg"):
            offsets[i, 0] *= 1.21
        elif k.endswith("Leg"):
            offsets[i, 1] *= 1.047
        elif k.endswith("Foot"):
            offsets[i, 1] *= 0.963
        elif k.endswith("Arm"):
            offsets[i] *= 0.87
    ends = [names[src.index(k)] for k in src.ends]
    return Rig(names, src.parents, offsets, ends=ends), mapping


def transfer():
    target, mapping = robot()
    raw = retarget(generate("walk_stop"), target, mapping, scale=0.8)
    fixed = raw
    for prefix in ("L_", "R_"):
        limb = Limb(*(prefix + k for k in ("UpLeg", "Leg", "Foot")))
        fixed = plant(fixed, limb, marker=prefix + "ToeBase", fade=0.1)
    return raw, fixed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    dest = p.parse_args().directory
    dest.mkdir(exist_ok=True, parents=True)
    rig, mapping = robot()
    save_rig(rig, dest / "robot.rig.json")
    (dest / "mapping.json").write_text(json.dumps(mapping, indent=2) + "\n")
    raw, fixed = transfer()
    save(raw, dest / "raw.json")
    save(fixed, dest / "pinned.json")
    save(fixed, dest / "pinned.bvh")
    print(json.dumps({"before": quality(raw), "after": quality(fixed)}, indent=2))
    np.testing.assert_allclose(fixed.rig.offsets, rig.offsets)


if __name__ == "__main__":
    main()
