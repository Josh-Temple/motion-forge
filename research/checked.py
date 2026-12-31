"""Evaluate the fixed post-join checks on original pairs and additional combinations."""

from collections import Counter
from pathlib import Path

from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.joining import checked_match

from .corpus import write_rows
from .edits import PAIRS

ADDITIONAL = [
    ("notice_turn", "sidestep"),
    ("walk_stop", "jump_land"),
    ("jump_land", "walk_stop"),
    ("sidestep", "run_brake"),
    ("weary", "sit_rise"),
]
LOCAL = (
    "velocity_change_max_m_s",
    "angle_step_max_deg",
    "root_accel_peak_m_s2",
    "support_pairs",
    "slide_mean_m_s",
    "float_max_m",
)
WHOLE = (
    "velocity_change_max_m_s",
    "angle_step_max_deg",
    "root_accel_peak_m_s2",
    "sole_penetration_max_m",
)


def rows():
    library = {name: generate(name) for name in ACTIONS}
    for group, pairs in (("initial", PAIRS), ("additional", ADDITIONAL)):
        for first, second in pairs:
            a, b = library[first], library[second]
            for n in (2, 9, 18, 30, 45):
                r = checked_match(a, b, n / a.fps, head=0.8, supports=SUPPORTS)
                row = dict(
                    group=group,
                    first=first,
                    second=second,
                    overlap=n,
                    proposed_frames=r["proposal"]["head_frames"],
                    selected_frames=r["head_frames"],
                    status=r["status"],
                    rejected="|".join(r["rejected"]),
                )
                for method in ("baseline", "candidate"):
                    metrics = r[method]
                    for area, fields in (("local", LOCAL), ("whole", WHOLE)):
                        for key in fields:
                            row[f"{method}_{area}_{key}"] = metrics[area][key] if metrics else None
                yield row


if __name__ == "__main__":
    report = list(rows())
    write_rows(Path("reports/checked_initial.csv"), report)
    print(Counter((r["group"], r["status"]) for r in report))
