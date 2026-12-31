"""Locate whole-study slide and rotation peaks on the 30 Hz viewer timeline."""

import argparse
import math
from pathlib import Path

from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.contacts import episodes
from motion_forge.metrics import body_diagnostics, infer_contacts

from .corpus import CACHE, MARKERS, measured, write_rows


def peaks(clip):
    xyz, world = clip.fk()
    body = body_diagnostics(clip, xyz, world)
    yield "rotation", body["peak_body_joint"], body["peak_body_frame"], body["peak_body_deg_s"]
    stances = episodes(infer_contacts(clip, MARKERS))
    # Avoid giving a precise time to numerical noise in a stationary foot.
    moving = [s for s in stances if s["pairs"] and s["slide_peak_m_s"] > 1e-7]
    if not moving:
        yield "slide", None, None, None
    else:
        best = max(moving, key=lambda s: s["slide_peak_m_s"])
        yield "slide", best["marker"], best["slide_peak_frame"], best["slide_peak_m_s"]


def on_video(frame, fps, seconds):
    if frame is None:
        return None
    return min(round(seconds * 30) - 1, math.floor(frame * 30 / fps + 0.5))


def rows(cache):
    for row in search("reference"):
        action = row["action"]
        for role, c in [
            ("reference", measured(row, cache)),
            ("block", generate(action, stage="block")),
            ("final", generate(action)),
        ]:
            for event, joint, frame, value in peaks(c):
                yield dict(
                    action=action,
                    role=role,
                    event=event,
                    joint=joint,
                    value=value,
                    frame=frame,
                    fps=c.fps,
                    video_frame=on_video(frame, c.fps, c.duration),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    write_rows(Path("reports/peaks.csv"), list(rows(parser.parse_args().cache)))
