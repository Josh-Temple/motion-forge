"""Verify decoded comparisons, timestamps and agreement with the authoring inputs."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.render import timed_board

from .corpus import CACHE, measured, write_rows


def verify(row, cache, media):
    action = row["action"]
    path = media / f"{action}.mp4"
    streams = json.loads(
        subprocess.check_output(
            ["ffprobe", "-loglevel", "error", "-print_format", "json", "-show_streams", path]
        )
    )["streams"]
    if (
        len(streams) != 1
        or streams[0]["codec_name"] != "h264"
        or streams[0]["r_frame_rate"] != "30/1"
    ):
        raise ValueError(f"expected one silent H264 stream at 30 Hz: {path}")
    v = streams[0]
    clips = [measured(row, cache), generate(action, stage="block"), generate(action)]
    board = timed_board(clips, human=True)
    if (
        (v["width"], v["height"]) != board.size
        or int(v["nb_frames"]) != board.frames
        or abs(float(v["duration"]) - clips[0].duration) > 0.0001
        or v["pix_fmt"] != "yuv420p"
    ):
        raise ValueError(f"wrong duration, count, size or chroma: {path}")
    # Decode every frame. Reproject three timepoints for spatial/temporal registration.
    w, h = board.size
    score = []
    samples = {0, board.frames // 2, board.frames - 1}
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
            cells = frame.reshape(3, h // 3, 3, w // 3, 3)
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
        "take": row["take"],
        "frames": board.frames,
        "seconds": clips[0].duration,
        "bytes": path.stat().st_size,
        "min_ink_iou": min(score),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    opts = parser.parse_args()
    rows = [verify(r, opts.cache, Path("viewer/media")) for r in search("reference")]
    write_rows(Path("reports/video.csv"), rows)
    print(sum(r["frames"] for r in rows), "decoded frames")
