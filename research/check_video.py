"""Verify decoded comparisons, timestamps and agreement with the authoring inputs."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

from examples.carry_sequence import build, comparison
from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.render import timed_board

from .checked import comparison as join_comparison
from .corpus import CACHE, measured, write_rows
from .elbows import comparison as elbow_comparison
from .showcase import comparison as plan_comparison
from .swing import comparison as swing_comparison
from .tripod import comparison as tripod_comparison


def verify(row, cache, media):
    clips = [measured(row, cache), generate(row["action"], stage="block"), generate(row["action"])]
    board = timed_board(clips, human=True)
    return verify_board(row["action"], row["take"], media, board, clips[0].duration)


def verify_board(action, take, media, board, duration):
    path = media / f"{action}.mp4"
    streams = json.loads(
        subprocess.check_output(
            ["ffprobe", "-loglevel", "error", "-print_format", "json", "-show_streams", path]
        )
    )["streams"]
    if (
        len(streams) != 1
        or streams[0]["codec_name"] != "h264"
        or streams[0]["r_frame_rate"] != f"{board.fps}/1"
    ):
        raise ValueError(f"expected one silent H264 stream at {board.fps} Hz: {path}")
    v = streams[0]
    if (
        (v["width"], v["height"]) != board.size
        or int(v["nb_frames"]) != board.frames
        or abs(float(v["duration"]) - duration) > 0.0001
        or v["pix_fmt"] != "yuv420p"
    ):
        raise ValueError(f"wrong duration, count, size or chroma: {path}")
    # Decode every frame. Reproject three timepoints for spatial/temporal registration.
    w, h = board.size
    score = []
    samples = {0, board.frames // 2, board.frames - 1}
    if action == "turn_run":
        samples.update({28, 46, 55, 64})
    if action == "swing":
        samples.update({20, 60, 100})
    with subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            path,
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
    ) as proc:
        for i in range(board.frames):
            frame = np.frombuffer(proc.stdout.read(w * h * 3), dtype=np.uint8).reshape(h, w, 3)
            cells = frame.reshape(
                len(board.views), board.cell[1], len(board.figures), board.cell[0], 3
            )
            if np.any((cells[:, :, :, :, 0] < 160).sum(axis=(1, 3)) < 200):
                raise ValueError(f"empty view: {path} frame {i}")
            if i in samples:
                original = np.asarray(board.frame(i))
                a, b = original[:, :, 0] < 160, frame[:, :, 0] < 160
                score.append(float(np.count_nonzero(a & b) / np.count_nonzero(a | b)))
        if proc.stdout.read(1) or proc.wait() != 0 or min(score) < 0.85:
            raise ValueError(f"decode/reprojection check failed {path}: {score}")
    return {
        "action": action,
        "take": take,
        "frames": board.frames,
        "seconds": duration,
        "bytes": path.stat().st_size,
        "min_ink_iou": min(score),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    opts = parser.parse_args()
    rows = [verify(r, opts.cache, Path("viewer/media")) for r in search("reference")]
    base, connected, _ = build()
    rows.append(
        verify_board(
            "sequence", "", Path("viewer/media"), comparison(base, connected), base.duration
        )
    )
    rows.append(verify_board("elbows", "", Path("viewer/media"), elbow_comparison(), 2.2))
    rows.append(verify_board("tripod", "", Path("viewer/media"), tripod_comparison(), 2.4))
    rows.append(verify_board("joins", "", Path("viewer/media"), join_comparison(), 4.0))
    rows.append(verify_board("swing", "", Path("viewer/media"), swing_comparison(), 2.0))
    rows.append(verify_board("turn_run", "", Path("viewer/media"), plan_comparison(), 2.0))
    write_rows(Path("reports/video.csv"), rows)
    print(sum(r["frames"] for r in rows), "decoded frames")
