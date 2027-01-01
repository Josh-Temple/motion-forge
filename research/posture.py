"""Same-time controls for added rotations. Inputs are authored clips and scalar summaries."""

import argparse
import csv
from pathlib import Path

import numpy as np

from motion_forge import save
from motion_forge.authoring import generate
from motion_forge.metrics import body_diagnostics, human_features, norm, quality, transition
from motion_forge.posture import rotate_window, weights
from motion_forge.render import timed_board, video

from .corpus import write_rows

STUDIES = {
    "sit_rise": ("trunk_tilt_p95_deg", [12, 18, 22, 26, 30], [0.77, 2.43]),
    "notice_turn": ("head_yaw_span_deg", [15, 25, 35, 45], [0.91]),
}


def windows(action, degrees, span, fps=60):
    half = round(span * fps)
    for seconds in STUDIES[action][2]:
        peak = round(seconds * fps)
        start, stop = peak - half, peak + half + 1
        if action == "sit_rise":
            yield "Spine", "X", degrees, start, peak, stop
            yield "Neck", "X", -degrees, start, peak, stop
        else:
            yield "Neck", "Y", degrees, start, peak, stop


def apply(clip, keys, curve):
    for key in keys:
        clip = rotate_window(clip, *key, curve=curve)
    return clip


def extra_motion(keys, curve, fps):
    # Only the added angle, with one sample of zero continuation on both sides.
    if not keys:
        return (0.0, 0.0, 0.0)
    _, _, amount, a, k, b = keys[0]
    change = np.pad(amount * weights(a, k, b, curve), 1)
    speed = np.abs(np.diff(change)) * fps
    acc = np.abs(np.diff(change, n=2)) * fps**2
    return float(max(speed)), float(max(acc)), float(max(acc[[0, k - a, -1]]))


def evaluate(action, original, keys, curve, degrees, span):
    c = apply(original, keys, curve)
    xyz, q = c.fk()
    p = original.fk()[0]
    info = human_features(c)
    quality_row = quality(c)
    speed, acc, boundary = extra_motion(keys, curve, c.fps)
    feet = [
        j
        for j, n in enumerate(c.rig.names)
        if n.endswith(("ToeBase", "Foot", "Heel", "ToeBase__end"))
    ]

    def side_gap(side):
        a, b = [c.rig.index(side + part) for part in ("Hand", "Leg")]
        return float(norm(xyz[:, a] - xyz[:, b]).min())

    return dict(
        action=action,
        curve=curve,
        degrees=degrees,
        half_s=span,
        added_peak_deg_s=speed,
        added_accel_max_deg_s2=acc,
        added_key_accel_deg_s2=boundary,
        trunk_tilt_p95_deg=info["trunk_tilt_p95_deg"],
        head_yaw_span_deg=info["head_yaw_span_deg"],
        head_lead_s=info["shoulder_peak_s"] - info["head_peak_s"],
        wrist_knee_min_m=min(map(side_gap, ("Left", "Right"))),
        angle_step_max_deg=quality_row["angle_step_max_deg"],
        angular_accel_peak_deg_s2=quality_row["angular_accel_peak_deg_s2"],
        p99_body_deg_s=body_diagnostics(c, xyz, q)["p99_body_deg_s"],
        velocity_change_max_m_s=transition(c, 0, len(c))["velocity_change_max_m_s"],
        rest_length_error_max_m=quality_row["rest_length_error_max_m"],
        foot_delta_max_m=float(norm(xyz[:, feet] - p[:, feet]).max()),
        root_delta_max_m=float(norm(c.root - original.root).max()),
    )


def matrix(action, original, minimum):
    feature, angles, _ = STUDIES[action]
    baseline = evaluate(action, original, [], "original", 0, 0.0)
    data = [baseline]
    for degrees in angles:
        for duration in (0.2, 0.4, 0.6):
            keys = list(windows(action, degrees, duration, original.fps))
            for curve in ("linear", "cosine", "quintic"):
                data.append(evaluate(action, original, keys, curve, degrees, duration))
    for r in data:
        limits = []
        if r[feature] < minimum:
            limits.append("below_reference_min")
        for field in ("foot_delta_max_m", "root_delta_max_m", "rest_length_error_max_m"):
            if r[field] > 1e-8:
                limits.append(field)
        for field in ("angle_step_max_deg", "velocity_change_max_m_s"):
            if r[field] > 1.5 * baseline[field]:
                limits.append(field)
        r["flags"] = "|".join(limits)
    candidates = [r for r in data if not r["flags"] and r["curve"] == "quintic"]
    selected = min(
        candidates, key=lambda r: (r["degrees"], r["velocity_change_max_m_s"]), default=baseline
    )
    for r in data:
        r["selected"] = int(r is selected)
    return data, selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("reports/posture.csv"))
    parser.add_argument(
        "--examples", type=Path, help="also write selected JSONs and silent comparison videos"
    )
    args = parser.parse_args()
    with Path("reports/profiles.csv").open(encoding="utf8") as f:
        minimum = {(r["action"], r["feature"]): float(r["minimum"]) for r in csv.DictReader(f)}
    rows = []
    for action, (feature, _, _) in STUDIES.items():
        original = generate(action)
        data, picked = matrix(action, original, minimum[action, feature])
        rows.extend(data)
        print(action, len(data), picked, flush=True)
        if args.examples and picked["curve"] != "original":
            folder = args.examples
            folder.mkdir(parents=True, exist_ok=True)
            keys = list(windows(action, picked["degrees"], picked["half_s"]))
            variants = [apply(original, keys, c) for c in ("linear", "quintic")]
            save(variants[-1], folder / (action + ".json"))
            video(
                timed_board([original, *variants], fps=60, human=True), folder / (action + ".mp4")
            )
    write_rows(args.out, rows)


if __name__ == "__main__":
    main()
