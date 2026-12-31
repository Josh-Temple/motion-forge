"""Build the three-view, three-track comparisons, optionally just stills."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.render import Board, timed_board, video, wire
from motion_forge.timeline import sample

from .corpus import CACHE, measured


def sheet(clips, path, view):
    """Column per instant, row per track. Same camera as a simultaneous comparison."""
    times = np.linspace(0, clips[0].duration, 8)
    figures = [wire(sample(c, times, 30), True) for c in clips]
    board = Board(figures, [view], cell=(236, 200))
    img = Image.new("RGB", (236 * 8, 200 * len(clips)))
    for i in range(8):
        frame = board.frame(i)
        for j in range(len(clips)):
            img.paste(frame.crop((236 * j, 0, 236 * (j + 1), 200)), (236 * i, 200 * j))
    img.save(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--output", type=Path, default=Path("viewer/media"))
    p.add_argument("--action")
    p.add_argument("--stills", action="store_true")
    args = p.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    rows = search("reference")
    if args.action and args.action not in [r["action"] for r in rows]:
        p.error("unknown action")
    for row in rows:
        action = row["action"]
        if args.action and args.action != action:
            continue
        clips = [measured(row, args.cache), generate(action, stage="block"), generate(action)]
        if args.stills:
            for view in ["front", "side", "oblique"]:
                sheet(clips, args.output / f"{action}_{view}.png", view)
        else:
            video(timed_board(clips, human=True), args.output / f"{action}.mp4")
        print(action, flush=True)


if __name__ == "__main__":
    main()
