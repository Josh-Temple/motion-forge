"""Inspect an edited clip against the selected Phase 01 examples, offline."""

import json
from importlib.resources import files

import numpy as np

from .catalog import search
from .metrics import body_diagnostics, human_features, infer_contacts, quality

MARKERS = ("LeftToeBase", "RightToeBase")


def ranges():
    """Independent copy of precomputed per-take aggregates, without any pose data."""
    return json.loads(files("motion_forge").joinpath("data/ranges.json").read_text("utf-8"))


def _compare(value, bounds):
    if value is None or bounds["n"] == 0:
        relation = "unavailable"
    elif round(value, 8) < round(bounds["minimum"], 8):
        relation = "below"
    elif round(value, 8) > round(bounds["maximum"], 8):
        relation = "above"
    else:
        relation = "within"
    return {"value": value, "relation": relation, **bounds}


def compare(clip, action, *, floor=0.0):
    """Report observations only. The study ranges are not acceptance thresholds.

    The floor is supplied by the caller. The 35 mm detector used for CMU and the
    benchmark videos is applied to a copy even if a support plan is present.
    """
    data = ranges()
    if action not in data:
        raise ValueError(f"unknown study action {action}")
    if not np.isfinite(floor) or len(clip) < 2:
        raise ValueError("use a finite floor and a clip with at least two samples")
    estimated = infer_contacts(clip, MARKERS, floor)
    feats = quality(estimated, floor=floor)
    feats.update(human_features(estimated, floor))
    xyz, world = estimated.fk()
    feats.update(body_diagnostics(estimated, xyz, world))
    feats["slide_35_m_s"] = feats["slide_mean_m_s"]
    feats["head_lead_s"] = feats["shoulder_peak_s"] - feats["head_peak_s"]
    # Check the same initial 100 ms hip line as in the study. Keep the input
    # frame unchanged. A large initial yaw makes world-X excursions misleading.
    r = clip.rig
    n = max(1, round(clip.fps * 0.10))
    lateral = np.median(xyz[:n, r.index("LeftUpLeg")] - xyz[:n, r.index("RightUpLeg")], axis=0)
    yaw = None
    if np.hypot(lateral[0], lateral[2]) > 1e-9:
        yaw = float(np.degrees(np.arctan2(-lateral[2], lateral[0])))
    warnings = []
    if "root_x_range_m" in data[action] and (yaw is None or abs(yaw) > 10):
        warnings.append("align_initial_forward_to_positive_z")
        feats["root_x_range_m"] = None
    if (
        "head_lead_s" in data[action]
        and min(feats["head_yaw_span_deg"], feats["shoulder_yaw_span_deg"]) < 1e-6
    ):
        warnings.append("heading_peak_undefined")
        feats["head_lead_s"] = None
    if feats["support_pairs"] == 0:
        warnings.append("no_inferred_support_pairs")
        feats["unsupported_longest_s"] = feats["pre_dip_m"] = feats["post_contact_drop_m"] = None
    if not np.isclose(clip.fps, 120, atol=0.01):
        warnings.append("sample_rate_differs_from_study")
    return {
        "corpus": "CMU / Bruce Hahne BVH 2010",
        "action": action,
        "takes": [
            row["take"] for row in search() if row["action"] == action and row["role"] != "context"
        ],
        "study_fps": 120,
        "clip_fps": clip.fps,
        "initial_yaw_deg": yaw,
        "markers": list(MARKERS),
        "reestimated_contacts": estimated.meta["contact_rule"],
        "inferred_support_pairs": feats["support_pairs"],
        "warnings": warnings,
        "interpretation": "Descriptive ranges only. No naturalness score or pass threshold.",
        "features": {key: _compare(feats[key], bounds) for key, bounds in data[action].items()},
    }
