"""Summarize like-for-like features. No score and no per-frame measured data."""

import json
from pathlib import Path
from statistics import median

from motion_forge.authoring import ACTIONS, generate
from motion_forge.metrics import human_features, infer_contacts

from .corpus import MARKERS, write_rows
from .viewer import read

FEATURES = {
    "walk_stop": "root_start_m_s root_end_m_s knee_max_deg wrist_forward_sd_m",
    "run_brake": "root_start_m_s root_end_m_s knee_max_deg root_y_range_m",
    "jump_land": "pre_dip_m unsupported_longest_s post_contact_drop_m root_y_range_m knee_max_deg",
    "notice_turn": "head_yaw_span_deg shoulder_yaw_span_deg head_lead_s root_x_range_m",
    "sit_rise": "root_y_range_m trunk_tilt_p95_deg knee_max_deg root_low_s",
    "pickup": "root_y_range_m wrist_min_m knee_max_deg trunk_tilt_p95_deg",
    "carry": "hand_gap_sd_m wrist_forward_sd_m root_path_per_s root_y_range_m",
    "sidestep": "root_x_range_m shoulder_yaw_span_deg knee_max_deg",
    "stumble": "trunk_tilt_p95_deg root_recovery_m root_y_range_m root_end_m_s",
    "weary": "root_path_per_s trunk_tilt_p95_deg wrist_forward_sd_m shoulder_yaw_span_deg",
}


def comparisons():
    studies = read("measured")
    authored = read("authored")
    diagnostics = {(r["action"], r["take"], r["role"]): r for r in read("diagnostics")}
    for row in studies + authored:
        role = row.get("stage", row.get("role"))
        if role == "pin":
            continue
        act = row["action"]
        row.update(diagnostics[act, row.get("take", ""), role])
        # Use the same height rule for all three columns. Planned event times differ.
        if role in {"block", "final"} and act == "jump_land":
            c = generate(act, stage=role)
            row.update(human_features(infer_contacts(c, MARKERS)))
        row["head_lead_s"] = float(row["shoulder_peak_s"]) - float(row["head_peak_s"])
    for act in ACTIONS:
        group = [r for r in studies if r["action"] == act and r["role"] != "context"]
        (ref,) = [r for r in group if r["role"] == "reference"]
        scores = {r["stage"]: r for r in authored if r["action"] == act}
        for metric in FEATURES[act].split() + ["slide_35_m_s", "p99_body_deg_s"]:
            values = [float(r[metric]) for r in group if r[metric] not in ("", None)]

            def get_value(row, metric=metric):
                return float(row[metric]) if row[metric] not in ("", None) else None

            yield dict(
                action=act,
                feature=metric,
                n=len(values),
                group_n=len(group),
                minimum=min(values) if values else None,
                median=median(values) if values else None,
                maximum=max(values) if values else None,
                take=ref["take"],
                reference=get_value(ref),
                block=get_value(scores["block"]),
                final=get_value(scores["final"]),
            )


def ranges(rows):
    """Only aggregate bounds, without any reference trajectory or authored scores."""
    data = {key: {} for key in ACTIONS}
    for row in rows:
        data[row["action"]][row["feature"]] = {
            key: (round(row[key], 8) if isinstance(row[key], float) else row[key])
            for key in ("n", "group_n", "minimum", "median", "maximum")
        }
    return data


if __name__ == "__main__":
    rows = list(comparisons())
    write_rows(Path("reports/profiles.csv"), rows)
    Path("src/motion_forge/data/ranges.json").write_text(
        json.dumps(ranges(rows), indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
