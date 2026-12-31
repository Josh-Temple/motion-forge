"""Test an uneven phase prescription on the synthetic six-leg rig."""

import argparse
from pathlib import Path

import numpy as np

from motion_forge.gait import gait
from motion_forge.metrics import quality
from motion_forge.multiped import example
from motion_forge.render import timed_board, video

from .corpus import write_rows

# Exploratory rounded cycle means. The pace, scale, support and skeleton are ours.
LAGS = (0, 0.58, 0.13, 0.49, 0.09, 0.67)
TIPS = [f"{side}{i}Tip" for side in ("Left", "Right") for i in range(3)]


def settings():
    yield "alternating", 0.59, None
    for duty in (
        0.50,
        0.53,
        0.54,
        0.55,
        0.57,
        0.59,
        0.60,
        0.61,
        0.62,
        0.63,
        0.65,
        0.67,
        0.69,
        0.71,
    ):
        yield "offset", duty, LAGS


def probes():
    for hz in (60, 120, 240, 480):
        for condition, duty, lags in settings():
            c = example(lags=lags, duty=duty, cycles=6, fps=hz)
            metrics = quality(c)
            results = gait(c, TIPS, (0.52, 1.12))
            phase = [v["lag_turns"] for v in results["limbs"].values()]
            if None in phase:
                raise ValueError("no relative timing in a periodic control")
            error = np.abs((np.asarray(phase) - LAGS + 0.5) % 1 - 0.5)
            yield dict(
                condition=condition,
                duty=duty,
                hz=hz,
                frames=len(c),
                mean_phase_error_turns=float(np.mean(error[1:])),
                max_phase_error_turns=float(np.max(error[1:])),
                **results["footprint"],
                **{f"support_{i}": n for i, n in results["simultaneous_contacts"].items()},
                angle_peak_deg_s=metrics["angle_step_max_deg"] * hz,
                slide_m_s=metrics["slide_mean_m_s"],
                penetration_m=metrics["penetration_max_m"],
                float_m=metrics["float_max_m"],
            )


def comparison():
    return timed_board(
        [example(), example(lags=LAGS, duty=0.5), example(lags=LAGS, duty=0.60)],
        views=("front", "side", "oblique", "top"),
        cell=(400, 200),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    write_rows(Path("reports/tripod.csv"), list(probes()))
    if args.video:
        video(comparison(), args.video)
