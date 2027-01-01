"""Stress-test point-contact timing vs authored plans across floor errors and rates."""

from pathlib import Path

from motion_forge.authoring import ACTIONS, generate
from motion_forge.contacts import agreement
from motion_forge.metrics import infer_contacts, support_metrics

from .corpus import MARKERS, write_rows

RULES = {
    "baseline": (0.035, 0.30, 0.06),
    "low": (0.010, 0.30, 0.06),
    "slow": (0.035, 0.10, 0.06),
    "tight": (0.005, 0.10, 0.04),
}


def probe(c, action, stage):
    xyz = c.fk()[0]
    planned = support_metrics(c, xyz)
    for floor in (0, -0.01, 0.01):
        for label, (height, vertical, duration) in RULES.items():
            est = infer_contacts(
                c, MARKERS, floor, clearance=height, vertical_speed=vertical, min_seconds=duration
            )
            agreement_stats = agreement(c, est)["pooled"]
            results = support_metrics(est, xyz, floor)
            yield dict(
                action=action,
                stage=stage,
                fps=c.fps,
                floor_offset_m=floor,
                rule=label,
                **{
                    k: agreement_stats[k]
                    for k in ("both", "extra", "missed", "neither", "precision", "recall", "iou")
                },
                **{
                    f"{edge}_{k}": value
                    for edge in ("onset", "release")
                    for k, value in agreement_stats[edge].items()
                },
                planned_pairs=planned["support_pairs"],
                estimated_pairs=results["support_pairs"],
                planned_slide_m_s=planned["slide_mean_m_s"],
                estimated_slide_m_s=results["slide_mean_m_s"],
            )


def observations():
    for fps in (24, 60, 120):
        for stage in ("block", "final"):
            for action in ACTIONS:
                c = generate(action, stage=stage, fps=fps)
                yield from probe(c, action, stage)


if __name__ == "__main__":
    write_rows(Path("reports/contact_events.csv"), list(observations()))
