"""Exercise a six-legged, multi-axis MuJoCo skeleton without simulating physics."""

import argparse
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco as mj
import numpy as np

from motion_forge.bvh import dumps, loads
from motion_forge.metrics import norm
from motion_forge.robotics import WXYZ, XYZ, hinge_clip
from motion_forge.rotation import angle, inv, mul

REV = "d015e9bfe441bd90ae431bac24c55cb74bdbce26"
URL = f"https://raw.githubusercontent.com/TuragaLab/flybody/{REV}/flybody/fruitfly/assets/fruitfly.xml"
DIGEST = "d14946fd0311025ecca70c8eeb5de80e1fe18700d3072be37ecbb18d33d80fd8"


def model_only(path, fetch):
    if path.is_file():
        raw = path.read_bytes()
    elif fetch:
        with urllib.request.urlopen(URL, timeout=30) as f:
            raw = f.read(1024 * 1024)
    else:
        raise FileNotFoundError("missing FlyBody XML. See research/README.md")
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("unexpected XML, review source and license")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(raw)
    tree = ET.fromstring(raw)
    for parent in tree.iter():
        for child in list(parent):
            if child.tag not in {"compiler", "default", "worldbody", "body", "joint", "freejoint"}:
                parent.remove(child)
    # No geometry, forces, actuation, training data, or dynamics are needed here.
    # Dummy compiler lower bounds allow a kinematics-only model without mass data.
    tree.find("compiler").attrib.update(boundmass="1e-6", boundinertia="1e-8")
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"))


def verify(path, fetch=False):
    m = model_only(path, fetch)
    time = np.arange(181) / 120
    poses = np.tile(m.qpos0, (len(time), 1))
    moving = 0
    for j in range(1, m.njnt):
        key = m.joint(j).name
        i = m.jnt_qposadr[j]
        lo, hi = m.jnt_range[j] if m.jnt_limited[j] else (-np.pi, np.pi)
        poses[:, i] = np.clip(poses[:, i], lo, hi)
        segments = [k for k in (1, 2, 3) if f"_T{k}_" in key]
        if segments:
            # Small, bounded test excursions, alternating the three-leg groups.
            phase = np.pi * (segments[0] + int(key.endswith("left")))
            margin = min(0.08, 0.15 * (hi - lo))
            centre = np.clip(m.qpos0[i], lo + margin, hi - margin)
            poses[:, i] = centre + margin * np.sin(2 * np.pi * 3 * time + phase + j * 0.11)
            moving += 1
    c = hinge_clip(
        m,
        poses,
        fps=120,
        scale=0.01,
        sources=[
            dict(id="FlyBody", url=URL, sha256=DIGEST, license="Apache-2.0"),
            dict(id="motion-forge/range-sweep", kind="procedural"),
        ],
    )
    pos, q = c.fk()
    data = mj.MjData(m)
    maximum = rotation = 0.0
    for i, row in enumerate(poses):
        data.qpos[:] = row
        mj.mj_kinematics(m, data)
        maximum = max(maximum, float(norm(pos[i] - data.xpos[1:][:, XYZ] * 0.01).max()))
        rotation = max(rotation, float(angle(mul(inv(q[i]), data.xquat[1:][:, WXYZ])).max()))
    back = loads(dumps(c))
    ids = [back.rig.index(k) for k in c.rig.names]
    error = float(norm(back.fk()[0][:, ids] - pos).max())
    if max(maximum, rotation, error) > 1e-8 or moving == 0:
        raise ValueError("check axes and units")
    return dict(
        model="FlyBody",
        revision=REV,
        source_sha256=DIGEST,
        version=mj.__version__,
        kind="synthetic hinge sweep",
        links=m.nbody - 1,
        hinges=m.njnt - 1,
        animated_leg_hinges=moving,
        frames=len(c),
        fps=c.fps,
        fk_position_max_m=maximum,
        fk_angle_max_rad=rotation,
        bvh_position_max_m=error,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(".local/flybody/fruitfly.xml"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.input, args.fetch), indent=2, allow_nan=False))
