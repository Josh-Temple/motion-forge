"""Reconstruct the two-row, three-view sheets used for the final paired reading."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from motion_forge.authoring import generate
from motion_forge.render import Board, wire
from motion_forge.timeline import sample

from .calibration import PREVIOUS, PROPOSAL

# Keep this key away from observers until their first impressions have been recorded.
ORDER = [
    ("jump_land", True),
    ("walk_stop", False),
    ("stumble", False),
    ("notice_turn", True),
    ("weary", True),
    ("run_brake", False),
]


# A separate, balanced comparison of the published A and B, with two identical pairs.
FINAL = [
    ("carry", "final", "block"),
    ("run_brake", "block", "final"),
    ("sit_rise", "final", "block"),
    ("weary", "block", "final"),
    ("pickup", "block", "block"),
    ("walk_stop", "final", "block"),
    ("notice_turn", "block", "final"),
    ("jump_land", "block", "final"),
    ("sidestep", "final", "block"),
    ("run_brake", "final", "final"),
    ("stumble", "block", "final"),
    ("pickup", "final", "block"),
]


def sheet(action, latest_first, path):
    clips = [generate(action, tuning=PREVIOUS), generate(action, tuning=PROPOSAL)]
    if latest_first:
        clips.reverse()
    draw(clips, path)


def draw(clips, path):
    times = np.linspace(0, clips[0].duration, 12)
    figures = [wire(sample(c, times, 30), True) for c in clips]
    w, h = 177, 142
    board = Board(figures, ["front", "side", "oblique"], cell=(w, h))
    image = Image.new("RGB", (w * len(times), h * 6 + 12), "#d9dfdb")
    for i in range(len(times)):
        frame = board.frame(i)
        for j in range(2):
            image.paste(frame.crop((j * w, 0, (j + 1) * w, 3 * h)), (i * w, j * (3 * h + 12)))
    image.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    out = args.output
    out.mkdir(exist_ok=True, parents=True)
    if args.final:
        for number, (action, top, bottom) in enumerate(FINAL, 1):
            draw([generate(action, stage=s) for s in (top, bottom)], out / f"{number:02}.png")
    else:
        for number, (action, latest_first) in enumerate(ORDER, 1):
            sheet(action, latest_first, out / f"{number:02}.png")
