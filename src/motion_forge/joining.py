"""Recheck the actual overlap and adjacent samples before proposing a trim."""

from dataclasses import asdict

import numpy as np

from .metrics import norm, quality, transition
from .support import stabilize
from .timeline import join, match_overlap


def joined(a, b, seconds, *, yaw=0.0, floor=0.0, supports=(), travel="position"):
    """Register, blend, then optionally correct the same half-open overlap."""
    out = join(a, b, seconds, yaw=yaw, travel=travel)
    if supports:
        window = (len(a) - round(seconds * a.fps), len(a))
        out = stabilize(out, supports, window=window, floor=floor)
    return out


def _after(a, b, seconds, yaw, floor, supports):
    out = joined(a, b, seconds, yaw=yaw, floor=floor, supports=supports)
    return assess_join(out, len(a) - round(seconds * out.fps), len(a), floor, supports)


def assess_join(out, start, stop, floor=0.0, supports=()):
    """Compare a specific overlap and the global peaks after actual stabilization."""
    local = transition(out, start, stop, floor=floor)
    baseline = quality(out, floor=floor)
    xyz = out.fk()[0]
    dv = norm(np.diff(xyz, n=2, axis=0)) * out.fps
    names = set(out.contacts)
    names.update(name for spec in supports for name in spec.sole)
    ids = [out.rig.index(key) for key in sorted(names)]
    penetration = float(max(0, floor - xyz[:, ids, 1].min())) if ids else None
    return dict(
        frames=len(out),
        local=local,
        whole={
            "velocity_change_max_m_s": float(dv.max()) if dv.size else None,
            "angle_step_max_deg": baseline["angle_step_max_deg"],
            "root_accel_peak_m_s2": baseline["root_accel_peak_m_s2"],
            "sole_penetration_max_m": penetration,
            "root_planar_path_m": baseline["root_planar_path_m"],
        },
    )


def rejection_reasons(base, proposed):
    rejected = []
    for tag, keys in (
        ("local", ("angle_step_max_deg", "root_accel_peak_m_s2")),
        ("whole", ("angle_step_max_deg", "root_accel_peak_m_s2", "velocity_change_max_m_s")),
    ):
        for key in keys:
            x, y = base[tag][key], proposed[tag][key]
            if x is None or y is None or y > x * 1.05 + 1e-7:
                rejected.append(f"{tag}.{key}")
    x = base["local"]["velocity_change_max_m_s"]
    y = proposed["local"]["velocity_change_max_m_s"]
    if x is None or y is None or x - y < max(1e-6, 0.01 * x):
        rejected.append("insufficient_velocity_improvement")
    if min(base["local"]["support_pairs"], proposed["local"]["support_pairs"]) == 0:
        rejected.append("insufficient_support")
    else:
        for tag, key, allowance in (
            ("local", "slide_mean_m_s", 1e-6),
            ("local", "float_max_m", 1e-4),
            ("whole", "sole_penetration_max_m", 1e-4),
        ):
            if proposed[tag][key] > base[tag][key] + allowance:
                rejected.append(f"{tag}.{key}")
    return rejected


_PEAK_KEYS = ("velocity_change_max_m_s", "angle_step_max_deg", "root_accel_peak_m_s2")


def source_peaks(a, b):
    inputs = [transition(c, 0, len(c)) for c in (a, b)]
    return {
        key: max(row[key] for row in inputs)
        if all(row[key] is not None for row in inputs)
        else None
        for key in _PEAK_KEYS
    }


def transition_warnings(after, source_peaks):
    region = after["local"]
    issues = []
    if region["stop"] - region["start"] < 3:
        issues.append("short_overlap")
    for key, peak in source_peaks.items():
        if peak is None or region[key] is None or region[key] > 1.25 * peak + 1e-7:
            issues.append("source_limit." + key)
    return issues


def checked_match(
    a, b, seconds=0.3, *, head=0.0, tail=0.0, yaw=0.0, joints=None, supports=(), floor=0.0
):
    """Compare a registration proposal to preserving both complete source clips.

    Only the proposed trim and the zero-trim reference are evaluated. Output is
    a decision record, never an implicit edit. Tasks with protected hand or
    contact events need an additional check of those events before applying it.
    """
    if not np.isfinite([seconds, yaw, floor]).all():
        raise ValueError("finite overlap, yaw and floor required")
    supports = tuple(supports)
    if any(s.marker not in a.contacts or s.marker not in b.contacts for s in supports):
        raise ValueError("checked stabilization requires both inputs to supply the support masks")
    plan = match_overlap(a, b, seconds, head=head, tail=tail, yaw=yaw, joints=joints)
    x, y = plan["tail_frames"], plan["head_frames"]
    base = _after(a, b, seconds, yaw, floor, supports)
    peaks = source_peaks(a, b)
    base_warnings = transition_warnings(base, peaks)
    other = None
    rejected = []
    status = "no_trim"
    if x or y:
        other = _after(a.crop(0, len(a) - x), b.crop(y, len(b)), seconds, yaw, floor, supports)
        rejected = rejection_reasons(base, other) + transition_warnings(other, peaks)
        if a.contacts.keys() != b.contacts.keys():
            rejected.append("different_contact_markers")
        status = "keep_full" if rejected else "suggest_trim"
    return dict(
        status=status,
        tail_frames=x if status == "suggest_trim" else 0,
        head_frames=y if status == "suggest_trim" else 0,
        overlap_frames=plan["overlap_frames"],
        fps=a.fps,
        yaw_rad=yaw,
        floor_m=floor,
        support_markers=sorted(a.contacts.keys() & b.contacts.keys()),
        stabilization=[asdict(s) for s in supports],
        proposal=plan,
        source_peaks=peaks,
        baseline_warnings=base_warnings,
        baseline=base,
        candidate=other,
        rejected=rejected,
    )
