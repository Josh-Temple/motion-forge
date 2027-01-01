"""Second pass. Compare upper body edits against the unmodified and single-pivot versions."""

import argparse
import csv
import json
from itertools import product
from pathlib import Path

import numpy as np

from motion_forge import save
from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.metrics import human_features, norm, quality, segment_distance, transition
from motion_forge.render import timed_board, video
from motion_forge.rotation import angle, rotate

from .corpus import CACHE, measured, write_rows
from .posture import STUDIES, apply, windows

FIRST = {"sit_rise": (22, 0.6), "notice_turn": (45, 0.4)}


def measures(c, xyz, q):
    """Compute only quantities defined comparably for the two skeletons."""
    r = c.rig

    def pt(name):
        return xyz[:, r.index(name)]

    head = rotate(q[:, r.index("Head")], [0, 0, 1])
    left = pt("LeftArm") - pt("RightArm")
    # A horizontal shoulder-line normal and a forward axis do not define yaw at a pole.
    valid = (norm(head[:, [0, 2]]) > 1e-6) & (norm(left[:, [0, 2]]) > 1e-6)
    delta = np.arctan2(head[:, 0], head[:, 2]) - np.arctan2(-left[:, 2], left[:, 0])
    rel = abs(np.rad2deg(np.arctan2(np.sin(delta[valid]), np.cos(delta[valid]))))
    pitch = abs(np.rad2deg(np.arcsin(np.clip(head[:, 1], -1, 1))))
    wrist = [norm(pt(s + "Hand") - pt(s + "Leg")) for s in ("Left", "Right")]
    f = human_features(c)
    return dict(
        frames=len(c),
        valid_yaw_frames=int(valid.sum()),
        head_shoulder_yaw_p95_deg=float(np.percentile(rel, 95)) if len(rel) else None,
        head_shoulder_yaw_max_deg=float(rel.max()) if len(rel) else None,
        abs_pitch_max_deg=float(pitch.max()),
        wrist_knee_min_m=float(np.min(wrist)),
        head_yaw_span_deg=f["head_yaw_span_deg"],
        shoulder_yaw_span_deg=f["shoulder_yaw_span_deg"],
        head_lead_s=f["shoulder_peak_s"] - f["head_peak_s"],
        trunk_tilt_p95_deg=f["trunk_tilt_p95_deg"],
    )


def authored(c, original):
    xyz, q = c.fk()
    r = c.rig
    left_right = ("Left", "Right")
    feet = [
        r.index(s + b) for s, b in product(left_right, ("ToeBase", "Foot", "Heel", "ToeBase__end"))
    ]
    gap = []
    for side in left_right:
        for hand, leg in product(
            (("ForeArm", "Hand"), ("Hand", "Hand__end")), (("UpLeg", "Leg"), ("Leg", "Foot"))
        ):
            gap.append(segment_distance(*(xyz[:, r.index(side + p)] for p in (*hand, *leg))))
    distance = np.min(gap, axis=0)
    forward = [rotate(q[:, r.index(n)], [0, 0, 1]) for n in ("Head", "Chest")]
    chest_angle = np.rad2deg(np.arccos(np.clip((forward[0] * forward[1]).sum(-1), -1, 1)))
    qr = quality(c)
    return {
        **measures(c, xyz, q),
        "arm_leg_min_m": float(distance.min()),
        "arm_leg_frame": int(distance.argmin()),
        "head_chest_max_deg": float(chest_angle.max()),
        "neck_local_max_deg": float(np.rad2deg(angle(c.local[:, r.index("Neck")])).max()),
        "angle_step_max_deg": qr["angle_step_max_deg"],
        "angular_accel_peak_deg_s2": qr["angular_accel_peak_deg_s2"],
        "velocity_change_max_m_s": transition(c, 0, len(c))["velocity_change_max_m_s"],
        "rest_length_error_max_m": qr["rest_length_error_max_m"],
        "foot_delta_max_m": float(norm(xyz[:, feet] - original.fk()[0][:, feet]).max()),
        "root_delta_max_m": float(norm(c.root - original.root).max()),
    }


def edits(action, total, span, chest, counter, arm):
    for seconds in STUDIES[action][2]:
        k, half = round(seconds * 60), round(span * 60)
        if action == "sit_rise":
            axis = "X"
            parts = {
                "Spine": total,
                "Neck": -counter // 2,
                "Head": -counter // 2,
                "LeftArm": -arm,
                "RightArm": -arm,
            }
        else:
            axis = "Y"
            parts = {"Chest": chest, "Neck": (total - chest + 1) // 2, "Head": (total - chest) // 2}
        for joint, value in parts.items():
            if value:
                yield (joint, axis, value, k - half, k, k + half + 1)


def candidates(action):
    yield ("original", 0, 0, 0, 0, 0, [])
    total, span = FIRST[action]
    yield (
        "first",
        total,
        span,
        0,
        total if action == "sit_rise" else 0,
        0,
        list(windows(action, total, span)),
    )
    grid = (
        product([22], [0.6], [0], [0, 6, 12, 18, 22], [0, 5, 10, 15, 20, 25])
        if action == "sit_rise"
        else product([45, 50], [0.4, 0.6], [10, 15, 20, 25], [0], [0])
    )
    for params in grid:
        yield ("distributed", *params, list(edits(action, *params)))


def flags(action, row, baseline, bounds):
    limits = []

    def require_range(name):
        low, high = bounds[action, name]
        if not low <= row[name] <= high:
            limits.append(name)

    require_range(STUDIES[action][0])
    for key in ("foot_delta_max_m", "root_delta_max_m", "rest_length_error_max_m"):
        if row[key] > 1e-8:
            limits.append(key)
    for key in ("angle_step_max_deg", "velocity_change_max_m_s"):
        if row[key] > 1.5 * baseline[key]:
            limits.append(key)
    if action == "sit_rise":
        if row["head_chest_max_deg"] > 40:
            limits.append("head_chest")
        if row["wrist_knee_min_m"] < baseline["wrist_knee_min_m"] - 1e-10:
            limits.append("wrist_knee")
    else:
        require_range("shoulder_yaw_span_deg")
        if row["head_lead_s"] < 0.05 - 1e-10:
            limits.append("head_lead")
        if row["valid_yaw_frames"] != row["frames"] or row["head_shoulder_yaw_max_deg"] > 65:
            limits.append("head_shoulder")
    return "|".join(limits)


def preference(r):
    if r["action"] == "sit_rise":
        return r["arm_deg"], r["abs_pitch_max_deg"]
    return r["total_deg"], r["head_shoulder_yaw_max_deg"], r["velocity_change_max_m_s"]


def run(action, bounds):
    original = generate(action)
    assert original.fps == 60
    rows = []
    plans = []
    clips = []
    for kind, total, span, chest, counter, arm, keys in candidates(action):
        c = apply(original, keys, "quintic")
        row = dict(
            action=action,
            version=kind,
            total_deg=total,
            half_s=span,
            chest_deg=chest,
            counter_deg=counter,
            arm_deg=arm,
            **authored(c, original),
        )
        row["flags"] = flags(action, row, rows[0] if rows else row, bounds)
        rows.append(row)
        plans.append(keys)
        clips.append(c)
    valid = [i for i, r in enumerate(rows) if r["version"] == "distributed" and not r["flags"]]
    index = min(valid, key=lambda i: preference(rows[i]), default=0)
    for i, r in enumerate(rows):
        r["selected"] = int(i == index)
    return rows, plans[index], (clips[0], clips[1], clips[index])


def widen(degrees, peaks, half):
    yield from edits("sit_rise", 22, 0.6, 0, 12, 0)
    for k in peaks:
        for side, value in [("Left", degrees), ("Right", -degrees)]:
            yield (side + "Arm", "Z", value, k - half, k, k + half + 1)


def wrist_span(c):
    wrists = c.fk()[0][:, [c.rig.index(side + "Hand") for side in ("Left", "Right")]]
    return float(norm(wrists[:, 0] - wrists[:, 1]).max())


def sideways(bounds):
    action = "sit_rise"
    original = generate(action)
    first = apply(original, windows(action, *FIRST[action]), "quintic")
    before = authored(original, original)
    span = wrist_span(original)
    data = []
    plans = []
    grid = [((100,), 75), ((100,), 90), ((68, 132), 30), ((68, 132), 42), ((68, 132), 54)]
    for size, (peaks, half) in product((2, 4, 6, 8, 10, 12), grid):
        plan = list(widen(size, peaks, half))
        c = apply(original, plan, "quintic")
        row = dict(
            action=action,
            side_deg=size,
            peaks=" ".join(map(str, peaks)),
            half_frames=half,
            base_wrist_span_m=span,
            wrist_span_m=wrist_span(c),
            **authored(c, original),
        )
        limits = [flags(action, row, before, bounds)]
        if row["arm_leg_min_m"] < before["arm_leg_min_m"] - 1e-10:
            limits.append("arm_leg")
        if row["wrist_span_m"] > 1.15 * span + 1e-10:
            limits.append("wrist_span")
        row["flags"] = "|".join(filter(None, limits))
        data.append(row)
        plans.append(plan)
    valid = [i for i, r in enumerate(data) if not r["flags"]]

    def rank(i):
        row = data[i]
        return row["side_deg"], row["wrist_span_m"], row["velocity_change_max_m_s"]

    index = min(valid, key=rank, default=None)
    for i, row in enumerate(data):
        row["selected"] = int(i == index)
    plan = plans[index] if index is not None else []
    return data, plan, (original, first, apply(original, plan, "quintic"))


def read_bounds():
    with Path("reports/profiles.csv").open(encoding="utf8") as f:
        return {
            (r["action"], r["feature"]): (float(r["minimum"]), float(r["maximum"]))
            for r in csv.DictReader(f)
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("reports"))
    p.add_argument(
        "--references", action="store_true", help="also measure the ten existing CMU trials"
    )
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument(
        "--examples", type=Path, help="write common JSON, BVH and verified MP4 comparisons"
    )
    args = p.parse_args()
    bounds = read_bounds()
    results = []
    videos = []
    plans = {}
    for action in FIRST:
        rows, keys, clips = run(action, bounds)
        results.extend(rows)
        print(action, len(rows), "feasible", sum(not r["flags"] for r in rows[2:]), flush=True)
        print(next(r for r in rows if r["selected"]), keys, flush=True)
        if action == "sit_rise":
            third, keys, clips = sideways(bounds)
            write_rows(args.out / "posture_sideways.csv", third)
            print(
                "sideways",
                len(third),
                "feasible",
                sum(not r["flags"] for r in third),
                keys,
                flush=True,
            )
        plans[action] = keys
        if args.examples and keys:
            from .check_video import verify_board

            folder = args.examples
            folder.mkdir(parents=True, exist_ok=True)
            for ext in (".json", ".bvh"):
                save(clips[-1], folder / (action + ext))
            board = timed_board(clips, fps=60, human=True)
            video(board, folder / (action + ".mp4"))
            videos.append(verify_board(action, "", folder, board, clips[0].duration))
    write_rows(args.out / "posture_balance.csv", results)
    if videos:
        write_rows(args.examples / "video_check.csv", videos)
        (args.examples / "rotations.json").write_text(json.dumps(plans) + "\n", encoding="utf-8")
    if args.references:
        refs = []
        for row in search():
            if row["action"] in FIRST and row["role"] in ("reference", "peer"):
                c = measured(row, args.cache)
                refs.append(dict(action=row["action"], take=row["take"], **measures(c, *c.fk())))
        write_rows(args.out / "posture_reference.csv", refs)


if __name__ == "__main__":
    main()
