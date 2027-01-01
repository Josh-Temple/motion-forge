"""Kinematic diagnostics only. None means unobservable, never a perfect score."""

from dataclasses import replace

import numpy as np
from scipy.ndimage import gaussian_filter1d

from .kinematics import runs
from .rotation import angle, inv, mul, rotate


def norm(a):
    return np.linalg.norm(a, axis=-1)


def _stat(fn, a):
    return float(fn(a)) if np.size(a) else None


def _p95(a):
    return _stat(lambda x: np.percentile(x, 95), a)


def point_support(
    heights, fps, floor=0.0, *, clearance=0.035, vertical_speed=0.3, min_seconds=0.06
):
    """Estimate a point's low, slow intervals from uniformly sampled heights in metres.

    A marker's effective floor can differ from that of its neighbours. The
    result describes one point. It does not measure loading or immobility.
    """
    y = np.asarray(heights)
    if (
        y.ndim != 1
        or not len(y)
        or y.dtype.kind not in "iuf"
        or not np.isfinite(y).all()
        or any(
            not np.isscalar(v) or np.asarray(v).dtype.kind not in "iuf" or not np.isfinite(v)
            for v in (fps, floor, clearance, vertical_speed, min_seconds)
        )
        or fps <= 0
        or min(clearance, vertical_speed, min_seconds) < 0
    ):
        raise ValueError("expected finite heights, positive fps and nonnegative contact settings")
    y = y.astype(float, copy=False)
    smoothed = gaussian_filter1d(y, max(0.5, fps * 0.018), mode="nearest")
    vy = np.gradient(smoothed) * fps if len(y) > 1 else np.zeros(1)
    # Include equality within a nanometre of FK roundoff at the floor.
    mask = (y <= floor + clearance + 1e-9) & (abs(vy) <= vertical_speed + 1e-9)
    for a, b in runs(mask):
        if b - a < fps * min_seconds:
            mask[a:b] = False
    return mask


def infer_contacts(
    clip, markers, floor=0.0, *, clearance=0.035, vertical_speed=0.3, min_seconds=0.06
):
    """Estimate point contacts independently of horizontal speed to avoid censoring slide."""
    markers = tuple(markers)
    if not markers or len(set(markers)) != len(markers):
        raise ValueError("expected unique markers")
    pos = clip.fk()[0]
    contacts = {}
    for name in markers:
        contacts[name] = point_support(
            pos[:, clip.rig.index(name), 1],
            clip.fps,
            floor,
            clearance=clearance,
            vertical_speed=vertical_speed,
            min_seconds=min_seconds,
        )
    return replace(
        clip,
        contacts=contacts,
        meta={
            **clip.meta,
            "contacts": "kinematic estimate",
            "contact_rule": {
                "floor_m": float(floor),
                "clearance_m": clearance,
                "vertical_m_s": vertical_speed,
                "min_s": min_seconds,
            },
        },
    )


def support_metrics(clip, pos, floor=0.0):
    slide, heights, floating, path = [], [], [], []
    result = {"support_markers": list(clip.contacts)}
    for name, mask in clip.contacts.items():
        point = pos[:, clip.rig.index(name)]
        height = point[:, 1] - floor
        heights.extend(height)
        floating.extend(np.maximum(0, height[mask]))
        steps = norm(np.diff(point[:, [0, 2]], axis=0))
        slide.extend(steps[mask[:-1] & mask[1:]] * clip.fps)
        for a, b in runs(mask):
            if b - a >= 2:
                path.append(steps[a : b - 1].sum())
    result.update(
        support_pairs=len(slide),
        stances=len(path),
        slide_mean_m_s=_stat(np.mean, slide),
        slide_p95_m_s=_p95(slide),
        stance_path_max_m=_stat(np.max, path),
        penetration_max_m=_stat(np.max, np.maximum(0, -np.asarray(heights))),
        float_mean_m=_stat(np.mean, floating),
        float_max_m=_stat(np.max, floating),
        support_fraction=float(np.mean(list(clip.contacts.values()))) if clip.contacts else None,
    )
    return result


def quality(clip, *, floor=0.0):
    p, _ = clip.fk()
    r = clip.rig
    errors = []
    for j in range(1, len(r)):
        errors.extend(abs(norm(p[:, j] - p[:, r.parents[j]]) - norm(r.offsets[j])))
    delta = mul(inv(clip.local[:-1]), clip.local[1:])
    degrees = np.rad2deg(angle(delta))
    peak = np.unravel_index(np.argmax(degrees), degrees.shape) if len(degrees) else None
    root_steps = norm(np.diff(p[:, 0, [0, 2]], axis=0))
    speed = root_steps * clip.fps
    k = max(1, round(clip.fps * 0.25))
    acc = norm(np.diff(p[:, 0], n=2, axis=0)) * clip.fps**2
    # q_i^-1 q_{i+1} in joint-local coordinates, invariant to quaternion double cover.
    d2 = angle(mul(inv(delta[:-1]), delta[1:])) * clip.fps**2
    return dict(
        frames=len(clip),
        fps=clip.fps,
        duration_s=clip.duration,
        rest_length_error_max_m=_stat(np.max, errors),
        angle_step_max_deg=_stat(np.max, degrees),
        angular_peak_deg_s=_stat(np.max, degrees * clip.fps),
        angular_p95_deg_s=_p95(degrees * clip.fps),
        angular_accel_peak_deg_s2=_stat(np.max, np.rad2deg(d2)),
        peak_joint=r.names[peak[1]] if peak else None,
        peak_frame=int(peak[0]) + 1 if peak else None,
        root_planar_path_m=float(root_steps.sum()),
        root_speed_peak_m_s=_stat(np.max, speed),
        root_start_m_s=_stat(np.mean, speed[:k]),
        root_end_m_s=_stat(np.mean, speed[-k:]),
        root_accel_peak_m_s2=_stat(np.max, acc),
        root_y_range_m=float(np.ptp(p[:, 0, 1])),
        **support_metrics(clip, p, floor),
    )


def seam(clip, index):
    """Compare the adjacent samples index-1 and index, plus velocity change if available."""
    if not 0 < index < len(clip):
        raise ValueError("seam index outside clip")
    xyz, _ = clip.fk()
    d = xyz[index] - xyz[index - 1]
    ang = angle(mul(inv(clip.local[index - 1]), clip.local[index]))
    dv = norm(d - xyz[index - 1] + xyz[index - 2]) * clip.fps if index >= 2 else []
    return {
        "max_joint_step_m": float(norm(d).max()),
        "max_rotation_step_deg": float(np.rad2deg(ang.max())),
        "max_velocity_change_m_s": _stat(np.max, dv),
    }


def transition(clip, start, stop, *, margin=0.1, floor=0.0):
    """Diagnostics across a whole overlap including neighbouring samples.

    The velocity change is the norm of adjacent world velocity differences.
    Inspect on a common timebase. Peaks include all joints, including end sites.
    """
    if not 0 <= start < stop <= len(clip) or not 0 <= margin < np.inf:
        raise ValueError("expected a half-open overlap and nonnegative finite margin")
    radius = round(margin * clip.fps)
    lo, hi = max(0, start - radius), min(len(clip), stop + radius)
    section = clip.crop(lo, hi)
    xyz = section.fk()[0]
    steps = norm(np.diff(xyz, axis=0))
    jumps = norm(np.diff(xyz, axis=0, n=2)) * section.fps
    peak = np.unravel_index(np.argmax(jumps), jumps.shape) if jumps.size else None
    metrics = quality(section, floor=floor)
    return dict(
        start=start,
        stop=stop,
        first=lo,
        last=hi - 1,
        joint_step_max_m=_stat(np.max, steps),
        velocity_change_max_m_s=_stat(np.max, jumps),
        velocity_change_joint=clip.rig.names[peak[1]] if peak else None,
        velocity_change_frame=lo + int(peak[0]) + 1 if peak else None,
        **{
            k: metrics[k]
            for k in (
                "angle_step_max_deg",
                "root_accel_peak_m_s2",
                "support_pairs",
                "slide_mean_m_s",
                "float_max_m",
                "penetration_max_m",
            )
        },
    )


def flexion(pos, a, b, c):
    """Angle between consecutive links, 0 for straight. Undefined for zero length."""
    u, v = pos[:, b] - pos[:, a], pos[:, c] - pos[:, b]
    if np.any(norm(u) * norm(v) < 1e-10):
        raise ValueError("flexion requires nonzero bones")
    return np.rad2deg(np.arctan2(norm(np.cross(u, v)), (u * v).sum(-1)))


def body_steps(rig, world):
    """Joint IDs and frame steps of the 17 human landmarks, degrees in world space."""
    r = rig
    tracked = [
        r.index(k)
        for k in ["Hips", "Neck", "Head"]
        + [
            side + joint
            for side in ("Left", "Right")
            for joint in ("Arm", "ForeArm", "Hand", "UpLeg", "Leg", "Foot", "ToeBase")
        ]
    ]
    q = world[:, tracked]
    movement = np.rad2deg(angle(mul(inv(q[:-1]), q[1:])))
    return tracked, movement


def body_diagnostics(c, xyz, world):
    """Localize rotation outliers and quantify the wrist, root and shoulder cues."""
    if len(c) < 2:
        raise ValueError("need at least two samples for body diagnostics")
    tracked, steps = body_steps(c.rig, world)
    i, j = np.unravel_index(steps.argmax(), steps.shape)
    # A sparse direction reversal can be invisible in endpoint-only comparisons.
    names = [c.rig.names[k] for k in tracked]
    clean = [k for k, name in enumerate(names) if not name.endswith(("Hand", "ToeBase"))]
    wrists, shoulders = (
        xyz[:, [c.rig.index(side + part) for side in ("Left", "Right")]] for part in ("Hand", "Arm")
    )
    relative = rotate(inv(world[:, 0, None]), wrists - shoulders)
    return dict(
        peak_body_joint=names[j],
        peak_body_frame=int(i + 1),
        peak_body_deg_s=float(steps.max() * c.fps),
        peak_excluding_hand_toe_deg_s=float(steps[:, clean].max() * c.fps),
        p99_body_deg_s=float(np.percentile(steps, 99) * c.fps),
        root_x_range_m=float(np.ptp(c.root[:, 0])),
        root_path_per_s=float(norm(np.diff(c.root[:, [0, 2]], axis=0)).sum() / c.duration),
        wrist_forward_sd_m=float(np.mean(np.std(relative[:, :, 2], axis=0))),
    )


def human_features(clip, floor=0.0):
    """Features for adapters with the MotionBuilder-style labels used in our study."""
    if len(clip) < 2:
        raise ValueError("need at least two samples for human features")
    r = clip.rig
    pos, world = clip.fk()

    def point(name):
        return pos[:, r.index(name)]

    _, movement = body_steps(r, world)
    knees = np.concatenate(
        [
            flexion(pos, *[r.index(side + k) for k in ("UpLeg", "Leg", "Foot")])
            for side in ("Left", "Right")
        ]
    )
    hands = np.stack([point(s + "Hand") for s in ("Left", "Right")], axis=1)
    gap = norm(hands[:, 1] - hands[:, 0])
    head = rotate(world[:, r.index("Head")], [0, 0, 1])
    shoulder = point("LeftArm") - point("RightArm")
    trunk = point("Neck") - clip.root
    lean = np.rad2deg(np.arctan2(norm(trunk[:, [0, 2]]), trunk[:, 1]))

    def yaw_stats(x, z):
        yaw = np.unwrap(np.arctan2(x, z))
        yaw = gaussian_filter1d(yaw, max(0.5, 0.04 * clip.fps))
        return float(np.rad2deg(np.ptp(yaw))), float(np.argmax(abs(np.gradient(yaw))) / clip.fps)

    head_range, head_t = yaw_stats(head[:, 0], head[:, 2])
    shoulder_range, shoulder_t = yaw_stats(-shoulder[:, 2], shoulder[:, 0])
    y = clip.root[:, 1]
    # Longest unsupported interval; report candidate events, not force plate contacts.
    air = runs(~np.any(list(clip.contacts.values()), axis=0)) if clip.contacts else []
    flight = [(a, b) for a, b in air if a and b < len(clip)]
    takeoff = landing = dip = settle = None
    flight_s = 0.0 if clip.contacts else None
    if flight:
        a, b = max(flight, key=lambda w: w[1] - w[0])
        flight_s = float((b - a) / clip.fps)
        takeoff, landing = float(a / clip.fps), float(b / clip.fps)
        dip = float(y[0] - min(y[:a]))
        settle = float(y[b] - min(y[b : b + max(1, round(0.4 * clip.fps))]))
    k = max(1, round(clip.fps * 0.25))
    return dict(
        body_world_step_max_deg=float(movement.max()),
        body_world_peak_deg_s=float(movement.max() * clip.fps),
        knee_max_deg=float(knees.max()),
        knee_p50_deg=float(np.median(knees)),
        trunk_tilt_p95_deg=_p95(lean),
        head_yaw_span_deg=head_range,
        shoulder_yaw_span_deg=shoulder_range,
        head_peak_s=head_t,
        shoulder_peak_s=shoulder_t,
        wrist_min_m=float(hands[:, :, 1].min() - floor),
        hand_gap_sd_m=float(gap.std()),
        root_low_s=float(y.argmin() / clip.fps),
        root_peak_s=float(y.argmax() / clip.fps),
        root_recovery_m=float(y[-k:].mean() - y.min()),
        unsupported_longest_s=flight_s,
        takeoff_candidate_s=takeoff,
        landing_candidate_s=landing,
        pre_dip_m=dip,
        post_contact_drop_m=settle,
    )


def point_segment_distance(point, a, b):
    """Distance to a finite segment. This is not a mesh collision test."""
    ab = b - a
    param = ((point - a) * ab).sum(-1, keepdims=True) / np.maximum(
        1e-20, (ab * ab).sum(-1, keepdims=True)
    )
    return norm(point - a - np.clip(param, 0, 1) * ab)


def segment_distance(a, b, c, d):
    """Shortest distance between 3D segments AB and CD, batched on the leading axes.

    Endpoints cover parallel and degenerate segments. For skew segments there
    is also an interior candidate when both closest line points lie in bounds.
    Distances describe centre lines, not the thickness of a limb.
    """
    a, b, c, d = np.broadcast_arrays(*(np.asarray(v, float) for v in (a, b, c, d)))
    if a.ndim < 1 or a.shape[-1] != 3:
        raise ValueError("expected 3D segment coordinates")
    ends = np.minimum.reduce(
        [
            point_segment_distance(a, c, d),
            point_segment_distance(b, c, d),
            point_segment_distance(c, a, b),
            point_segment_distance(d, a, b),
        ]
    )
    u, v, w = b - a, d - c, c - a
    normal = np.cross(u, v)
    squared = np.sum(normal**2, axis=-1)

    def parameter(direction):
        numerator = np.sum(np.cross(w, direction) * normal, axis=-1)
        return np.divide(numerator, squared, out=np.zeros_like(squared), where=squared > 0)

    s, t = parameter(v), parameter(u)
    inside = (squared > 0) & (0 <= s) & (s <= 1) & (0 <= t) & (t <= 1)
    between = norm(w + t[..., None] * v - s[..., None] * u)
    return np.where(inside, np.minimum(ends, between), ends)


def braking(clip, *, window=0.25, high=2.0, low=0.35, horizon=2.5):
    """Look for a fast interval followed by a disjoint slow one, plus running pose cues.

    Speeds refer to the root on the ground plane. Durations are in seconds.
    The interval between the end of the fast window and the start of the slow
    window is bounded by horizon. Angle and correlation estimates require the
    human joint labels and are restricted to the centres of fast windows.
    """
    if not np.isfinite([window, high, low, horizon]).all() or not (
        window > 0 and high > low >= 0 and horizon >= 0
    ):
        raise ValueError("expected a positive window, high > low >= 0 and a nonnegative horizon")
    k = max(1, round(window * clip.fps))
    steps = norm(np.diff(clip.root[:, [0, 2]], axis=0)) * clip.fps
    speed = np.convolve(steps, np.full(k, 1.0 / k), "valid") if len(steps) >= k else np.empty(0)
    starts = np.arange(len(speed))
    fast = starts[speed >= high]
    # The latest preceding high window has the smallest nonnegative gap.
    prev = np.searchsorted(fast, starts - k, side="right") - 1
    eligible = prev >= 0
    eligible[eligible] &= starts[eligible] - fast[prev[eligible]] - k <= horizon * clip.fps
    hits = starts[eligible & (speed <= low)]
    slow = int(hits[0]) if hits.size else None
    ids = fast + k // 2
    if slow is not None:
        ids = ids[ids < slow]
    result = dict(
        window_steps=k,
        high_m_s=high,
        low_m_s=low,
        horizon_s=horizon,
        peak_window_m_s=_stat(np.max, speed),
        slowest_after_high_m_s=_stat(np.min, speed[eligible]),
        stop_candidate=bool(hits.size) if len(steps) >= 2 * k else None,
        slow_start_s=slow / clip.fps if slow is not None else None,
        fast_centres=len(ids),
        knee_p95_deg=None,
        elbow_p95_deg=None,
        elbow_p05_deg=None,
        arm_elbow_corr=None,
        wrist_height_p95_m=None,
        trailing_leg_p95_deg=None,
        opposite_corr=None,
    )
    if not len(ids):
        return result
    pos, world = clip.fk()
    local = rotate(inv(world[ids, 0, None]), pos[ids] - pos[ids, 0, None])
    r = clip.rig
    lag, arm_z, wrist_y = [], [], []
    for key, joints in (("knee", ("UpLeg", "Leg", "Foot")), ("elbow", ("Arm", "ForeArm", "Hand"))):
        angles = []
        for side in ("Left", "Right"):
            a, b, c = (r.index(side + k) for k in joints)
            angles.extend(flexion(local, a, b, c))
            if key == "knee":
                hip_to_foot = local[:, c] - local[:, a]
                lag.extend(np.rad2deg(np.arctan2(-hip_to_foot[:, 2], -hip_to_foot[:, 1])))
            else:
                arm_z.extend(local[:, b, 2] - local[:, a, 2])
                wrist_y.extend(local[:, c, 1] - local[:, a, 1])
        result[f"{key}_p95_deg"] = _p95(angles)
        if key == "elbow":
            result["elbow_p05_deg"] = float(np.percentile(angles, 5))
            result["wrist_height_p95_m"] = _p95(wrist_y)
            if len(ids) >= 3 and min(np.std(arm_z), np.std(angles)) > 1e-9:
                result["arm_elbow_corr"] = float(np.corrcoef(arm_z, angles)[0, 1])
    result["trailing_leg_p95_deg"] = _p95(lag)
    hands = local[:, r.index("LeftHand"), 2] - local[:, r.index("RightHand"), 2]
    feet = local[:, r.index("RightFoot"), 2] - local[:, r.index("LeftFoot"), 2]
    if len(ids) >= 3 and min(hands.std(), feet.std()) > 1e-9:
        result["opposite_corr"] = float(np.corrcoef(hands, feet)[0, 1])
    return result
