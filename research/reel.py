"""Package the ten 3x3 comparisons as a silent, chaptered MP4 without re-encoding."""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from motion_forge.authoring import ACTIONS

CREDIT = (
    "The data used in this project was obtained from mocap.cs.cmu.edu. "
    "The database was created with funding from NSF EIA-0196217. "
    "Bruce Hahne BVH conversion. Trimmed and projected into wire figures. "
    "Columns: CMU excerpt, original A, original B. Rows: front, side, oblique."
)


def decoded(path):
    """One signature for each decoded native YUV frame, in presentation order."""
    lines = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-f",
            "framehash",
            "-",
        ],
        text=True,
    ).splitlines()
    return [line.split(",")[-1].strip() for line in lines if not line.startswith("#")]


def verify(movie, inputs):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-show_chapters",
                "-of",
                "json",
                movie,
            ]
        )
    )
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    if (
        len(video) != 1
        or any(s["codec_type"] == "audio" for s in info["streams"])
        or video[0]["codec_name"] != "h264"
        or video[0]["r_frame_rate"] != "30/1"
        or (video[0]["width"], video[0]["height"]) != (1200, 900)
        or info["format"]["tags"]["comment"] != CREDIT
    ):
        raise ValueError("unexpected video format or missing attribution")
    expected = []
    for path, chapter, (seconds, title) in zip(
        inputs, info["chapters"], ACTIONS.values(), strict=True
    ):
        begin = len(expected) / 30
        frames = decoded(path)
        if (
            len(frames) != round(seconds * 30)
            or title != chapter["tags"]["title"]
            or abs(float(chapter["start_time"]) - begin) > 1e-4
            or abs(float(chapter["end_time"]) - begin - seconds) > 1e-4
        ):
            raise ValueError(f"chapter mismatch at {title}")
        expected.extend(frames)
    pts = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "packet=pts_time",
                "-of",
                "json",
                movie,
            ]
        )
    )["packets"]
    times = sorted(float(p["pts_time"]) for p in pts)
    if (
        len(times) != len(expected)
        or any(abs(t - i / 30) > 1e-5 for i, t in enumerate(times))
        or decoded(movie) != expected
    ):
        raise ValueError("changed timestamps, frame content or frame order")
    return len(times)


def package(path, media=Path("viewer/media")):
    if path.suffix.lower() != ".mp4" or path.exists():
        raise ValueError("select a new MP4 output path")
    path.parent.mkdir(parents=True, exist_ok=True)
    inputs = [media / (name + ".mp4") for name in ACTIONS]
    with TemporaryDirectory(dir=path.parent) as tmp:
        folder = Path(tmp)
        tracks = []
        metadata = [";FFMETADATA1", "title=Motion Forge · Phase 01", "comment=" + CREDIT]
        cursor = 0
        for i, (original, (seconds, label)) in enumerate(
            zip(inputs, ACTIONS.values(), strict=True)
        ):
            # Safe, local filenames for the FFmpeg concat demuxer.
            local = folder / f"{i}.mp4"
            local.symlink_to(original.resolve(strict=True))
            tracks.append("file " + local.name)
            size = round(seconds * 30)
            metadata += [
                "[CHAPTER]",
                "TIMEBASE=1/30",
                "START=" + str(cursor),
                "END=" + str(cursor + size),
                "title=" + label,
            ]
            cursor += size
        lst, meta = folder / "list.txt", folder / "chapters.txt"
        lst.write_text("\n".join(tracks) + "\n", encoding="utf-8")
        meta.write_text("\n".join(metadata) + "\n", encoding="utf-8")
        movie = folder / "joined.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-f",
                "concat",
                "-i",
                lst,
                "-f",
                "ffmetadata",
                "-i",
                meta,
                "-map",
                "0:v:0",
                "-c:v",
                "copy",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-movflags",
                "+faststart",
                movie,
            ],
            check=True,
        )
        count = verify(movie, inputs)
        movie.rename(path)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    count = package(args.output)
    print(f"{len(ACTIONS)} chapters, {count} matching frames, {count / 30:.2f} seconds")
