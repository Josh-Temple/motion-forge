"""Conservative contact repair. No learned or perceptual naturalness score."""

from dataclasses import asdict

import numpy as np

from .metrics import norm, quality
from .support import stabilize


def _measure(clip, pos0, soles, floor):
    p = clip.fk()[0]
    metrics = quality(clip, floor=floor)
    stats = {
        k: metrics[k]
        for k in (
            "support_pairs",
            "slide_mean_m_s",
            "slide_p95_m_s",
            "stance_path_max_m",
            "float_max_m",
            "angular_peak_deg_s",
            "root_accel_peak_m_s2",
            "rest_length_error_max_m",
        )
    }
    dv = norm(np.diff(p, n=2, axis=0)) * clip.fps
    stats.update(
        velocity_change_max_m_s=float(dv.max()) if dv.size else None,
        sole_penetration_m=float(max(0, floor - p[:, soles, 1].min())),
        max_edit_m=float(norm(p - pos0).max()),
    )
    return stats


def _violations(row, original, max_growth, max_edit):
    rejected = []
    if row["slide_mean_m_s"] >= original["slide_mean_m_s"] - 1e-6:
        rejected.append("no_slide_reduction")
    for key in ("slide_p95_m_s", "stance_path_max_m", "rest_length_error_max_m"):
        if row[key] > original[key] + 1e-7:
            rejected.append(key)
    for key in ("float_max_m", "sole_penetration_m"):
        if row[key] > original[key] + 1e-4:
            rejected.append(key)
    for key in ("velocity_change_max_m_s", "angular_peak_deg_s", "root_accel_peak_m_s2"):
        if row[key] > original[key] * (1 + max_growth) + 1e-7:
            rejected.append(key)
    if row["max_edit_m"] > max_edit:
        rejected.append("max_edit_m")
    return rejected


def refine(clip, supports, *, floor=0.0, max_growth=0.05, max_edit=None):
    """Try six stabilizations with the same masks, retaining the input if all fail.

    Returns a new clip and a JSON-compatible audit. max_growth is a fraction of
    each whole-clip peak. max_edit bounds the displacement of every joint (m).
    This only evaluates the supplied annotations on flat ground. A wrong mask
    can make even an accepted repair inappropriate.
    """
    supports = tuple(supports)
    if (
        not supports
        or len({s.marker for s in supports}) != len(supports)
        or {s.marker for s in supports} != clip.contacts.keys()
    ):
        raise ValueError(
            "provide exactly one support for every contact mask, with no missing masks"
        )
    pos0 = clip.fk()[0]
    ids = [s.limb.indices(clip.rig) for s in supports]
    length = min(
        float((norm(pos0[:, a] - pos0[:, b]) + norm(pos0[:, b] - pos0[:, c])).min())
        for a, b, c in ids
    )
    soles = [clip.rig.index(name) for s in supports for name in (s.marker, *s.sole)]
    before = _measure(clip, pos0, soles, floor)
    error = max(
        before["stance_path_max_m"] or 0, before["sole_penetration_m"], before["float_max_m"] or 0
    )
    limit = min(0.2 * length, 2 * error + 0.001 * length) if max_edit is None else max_edit
    if not np.isfinite([floor, max_growth, limit]).all() or min(max_growth, limit) < 0:
        raise ValueError("finite floor and finite nonnegative limits required")
    trials = []
    audit = dict(
        version="motion-forge-refine/1",
        fps=clip.fps,
        frames=len(clip),
        floor_m=floor,
        max_growth=max_growth,
        max_edit_m=limit,
        supports=[asdict(s) for s in supports],
        contact_method=clip.meta.get("contacts", "provided"),
        input=before,
        trials=trials,
        selected=None,
    )
    best, key = clip, None
    if len(clip) < 3 or not before["support_pairs"]:
        audit["status"] = "insufficient_samples"
    elif before["slide_mean_m_s"] <= 1e-6:
        audit["status"] = "already_stationary"
    else:
        for smoothing, reserve, preserve in (
            (0.02, 0, True),
            (0.045, 0, True),
            (0.08, 0, True),
            (0.02, 0, False),
            (0.045, 10, False),
            (0.08, 10, False),
        ):
            settings = dict(
                smoothing=smoothing, reserve=reserve, preserve_swing=preserve, max_drop=0.1 * length
            )
            candidate = stabilize(clip, supports, floor=floor, **settings)
            row = _measure(candidate, pos0, soles, floor)
            rejected = _violations(row, before, max_growth, limit)
            trials.append(dict(settings=settings, metrics=row, rejected=rejected))
            rank = (
                round(row["slide_mean_m_s"], 6),
                row["max_edit_m"],
                row["velocity_change_max_m_s"],
            )
            if not rejected and (key is None or rank < key):
                key, best = rank, candidate
                audit["selected"] = len(trials) - 1
        audit["status"] = "kept_input" if key is None else "repaired"
    audit["output"] = before.copy() if key is None else trials[audit["selected"]]["metrics"].copy()
    return best.edited(f"refine {audit['status']} max_growth={max_growth} max_edit={limit}"), audit
