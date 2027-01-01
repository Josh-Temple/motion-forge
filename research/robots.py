"""Validate two public MJCF trees offline. This never sends commands to a robot."""

import argparse
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.optimize import least_squares

from motion_forge.authoring import generate
from motion_forge.metrics import norm, quality
from motion_forge.multiped import example
from motion_forge.robotics import WXYZ, XYZ, hinge_clip
from motion_forge.rotation import angle, inv, mul, rotate

REV = "75baad4273c9baa79bbafd158a96098831a96b3a"
BASE = f"https://raw.githubusercontent.com/google-deepmind/mujoco_menagerie/{REV}"
HASH = {
    "g1": "106adfe8ad759da081d4eaef3a34fc28d6c4c99f3c7f4a385decbac402a51489",
    "go2": "50adb09a4365293e2acdaf2010ae35a82b0f09fea18ae51806fef91e310ed04a",
}
NATIVE = np.argsort(XYZ)


def model_tree(name, cache, fetch):
    rel = f"unitree_{name}/{name}.xml"
    path = cache / rel
    if path.is_file():
        raw = path.read_bytes()
    elif fetch:
        with urllib.request.urlopen(f"{BASE}/{rel}", timeout=30) as f:
            raw = f.read(1024 * 1024)
    else:
        raise FileNotFoundError(f"{path} missing. See research/README.md")
    if hashlib.sha256(raw).hexdigest() != HASH[name]:
        raise ValueError(f"check the model revision and license first: {rel}")
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as f:
            f.write(raw)
    # Only parse pinned, mesh-free kinematics. Foot contacts are sphere centres.
    root = ET.fromstring(raw)
    for element in list(root):
        if element.tag not in {"compiler", "default", "worldbody", "keyframe"}:
            root.remove(element)
    root.find("keyframe/key").attrib.pop("ctrl")
    foot = root.find(".//default[@class='foot']/geom")
    radius = float(foot.get("size"))
    sites = {}
    for parent in root.iter():
        for geom in list(parent.findall("geom")):
            if geom.get("class") == "foot":
                body = parent.get("name")
                group = sites.setdefault(body, [])
                marker = f"{body}_{len(group)}"
                group.append(marker)
                ET.SubElement(parent, "site", name=marker, pos=geom.get("pos", foot.get("pos")))
            parent.remove(geom)
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    return model, sites, radius


def goals(name, model, sites, radius, scale, bias):
    human = name == "g1"
    c = generate("walk_stop") if human else example(2)
    p, q = c.fk()
    rows = np.tile(model.key_qpos[0], (len(c), 1))
    rows[:, :3] = c.root[:, NATIVE] * scale
    rows[:, 2] += bias
    rows[:, 3:7] = q[:, 0][:, np.argsort(WXYZ)]
    data = mj.MjData(model)
    data.qpos[:] = model.qpos0
    mj.mj_forward(model, data)
    targets, masks = {}, {}
    for body, markers in sites.items():
        positions = np.array([data.site(m).xpos[XYZ] for m in markers])
        if human:
            side = "Left" if body.startswith("left") else "Right"
            sign = 1 if side == "Left" else -1
            toe = side + "ToeBase"
            centre = positions[positions[:, 2] == positions[:, 2].max()].mean(axis=0)
            desired = p[:, c.rig.index(toe)] * scale
            desired += centre - [sign * 0.095 * scale, centre[1] - radius, 0.155 * scale]
            ankle = q[:, c.rig.index(side + "Foot")]
            targets[body] = desired[:, None] + rotate(ankle[:, None], positions - centre)
            for marker, offset in zip(markers, positions, strict=True):
                if offset[2] == centre[2]:
                    masks[marker] = c.contacts[toe]
            # Map the sagittal upper arm swing onto the corresponding hinge.
            arm = p[:, c.rig.index(side + "ForeArm")] - p[:, c.rig.index(side + "Arm")]
            shoulder = model.joint(side.lower() + "_shoulder_pitch_joint")
            rows[:, shoulder.qposadr[0]] = np.arctan2(-arm[:, 2], -arm[:, 1])
        else:
            side = "Left" if body[1] == "L" else "Right"
            row = "0" if body[0] == "F" else "1"
            tip = side + row + "Tip"
            desired = p[:, c.rig.index(tip)] * scale
            neutral = c.rig.offsets[c.rig.index(side + row + "Base")]
            desired += [
                positions[0, 0] - scale * (0.098 if side == "Left" else -0.098),
                radius,
                positions[0, 2] - scale * neutral[2],
            ]
            targets[body] = desired[:, None]
            masks[markers[0]] = c.contacts[tip]
    return c, rows, targets, masks


def solve(model, rows, sites, targets):
    data = mj.MjData(model)
    for body, markers in sites.items():
        ids = [model.site(m).id for m in markers]
        link = model.body(body).id
        joints = []
        while link > 1:
            joints.append(model.body_jntadr[link])
            link = model.body_parentid[link]
        cols = model.jnt_qposadr[joints]
        bounds = model.jnt_range[joints].T
        x = rows[0, cols].copy()
        if len(x) == 6:
            x[[1, 2, 5]] = [-0.2, 0.4, -0.2]
        for row, goal in zip(rows, targets[body], strict=True):
            data.qpos[:] = row

            def residual(a, cols=cols, ids=ids, goal=goal):
                data.qpos[cols] = a
                mj.mj_forward(model, data)
                return (data.site_xpos[ids][:, XYZ] - goal).ravel()

            fit = least_squares(residual, x, bounds=bounds, gtol=1e-10, max_nfev=120)
            if not fit.success:
                raise RuntimeError(f"IK did not converge on {body}")
            row[cols] = x = fit.x


def verify(name, cache, fetch=False, scale=None, bias=0.0):
    model, sites, radius = model_tree(name, cache, fetch)
    if scale is None:
        scale = 0.74 if name == "g1" else 0.55
    src, rows, targets, masks = goals(name, model, sites, radius, scale, bias)
    solve(model, rows, sites, targets)
    markers = [s for names in sites.values() for s in names]
    c = hinge_clip(
        model,
        rows,
        fps=src.fps,
        sites=markers,
        contacts=masks,
        sources=[*src.sources, dict(id=name, revision=REV, license="Unitree BSD-3-Clause")],
    )
    p, world = c.fk()
    n = model.nbody - 1
    max_m = max_rad = 0.0
    data = mj.MjData(model)
    for i, sample in enumerate(rows):
        data.qpos[:] = sample
        mj.mj_forward(model, data)
        truth = np.concatenate([data.xpos[1:], [data.site(m).xpos for m in markers]])[:, XYZ]
        max_m = max(max_m, float(norm(truth - p[i]).max()))
        delta = mul(inv(world[i, :n]), data.xquat[1:][:, WXYZ])
        max_rad = max(max_rad, float(angle(delta).max()))
    if max(max_m, max_rad) > 1e-8:
        raise ValueError("model/clip discrepancy")
    err = norm(p[:, n:] - np.concatenate(list(targets.values()), axis=1))
    score = quality(c, floor=radius)
    return dict(
        model=name,
        source=src.sources[0]["id"],
        version=mj.__version__,
        links=n,
        hinges=model.njnt - 1,
        sites=len(markers),
        radius_m=radius,
        scale=scale,
        vertical_bias_m=bias,
        frames=len(c),
        fk_position_max_m=max_m,
        fk_angle_max_rad=max_rad,
        site_goal_max_m=float(err.max()),
        site_goal_rms_m=float(np.sqrt(np.mean(err**2))),
        foot_sphere_penetration_max_m=float(max(0, radius - p[:, n:, 1].min())),
        **{
            k: score[k]
            for k in (
                "angle_step_max_deg",
                "slide_mean_m_s",
                "float_max_m",
                "support_pairs",
                "rest_length_error_max_m",
            )
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".local/menagerie"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    results = [
        verify(name, args.cache, args.fetch, scale=0.8, bias=bias)
        for name, adjustment in (("g1", -0.05), ("go2", -0.03))
        for bias in (0.0, adjustment)
    ]
    print(json.dumps(results, indent=2, allow_nan=False))
