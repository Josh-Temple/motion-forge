"""Orthographic wire figures, with one fixed scale and timebase per comparison."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .rotation import rotate
from .timeline import sample

VIEWS = {"front": 0.0, "side": 90.0, "oblique": 45.0}
PAPER = "#f8faf9"
INK = "#182738"
LEFT = "#008377"
RIGHT = "#485a78"


@dataclass
class Wire:
    points: np.ndarray
    edges: list
    colors: list


def wire(clip, human=False):
    """For comparisons, select corresponding body landmarks and exclude fingers."""
    p, q = clip.fk()
    r = clip.rig
    if not human:
        edges = [(i, j) for j, i in enumerate(r.parents) if i >= 0]
        colors = [
            LEFT if k.startswith("Left") else RIGHT if k.startswith("Right") else INK
            for k in r.names
        ]
        return Wire(p, edges, colors)

    def point(k):
        return p[:, r.index(k)]

    # The small heading bar is an orientation axis, never a measured eye gaze.
    head = point("Head")
    top = point("Head__end")
    centre = 0.5 * (point("LeftArm") + point("RightArm"))
    face = 0.59 * top + 0.41 * head
    points = [
        point("Hips"),
        point("Spine"),
        centre,
        head,
        face,
        top,
        face + rotate(q[:, r.index("Head")], [0, 0, 0.104]),
    ]
    edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (4, 6)]
    colors = [INK] * len(points)
    for side, color in [("Left", LEFT), ("Right", RIGHT)]:
        for start, chain in [
            (0, ["UpLeg", "Leg", "Foot", "ToeBase"]),
            (2, ["Arm", "ForeArm", "Hand"]),
        ]:
            prev = start
            for k in chain:
                edges.append((prev, len(points)))
                prev = len(points)
                points.append(point(side + k))
                colors.append(color)
    return Wire(np.stack(points, axis=1), edges, colors)


def project(points, view):
    x, y, z = np.moveaxis(points, -1, 0)
    if view == "top":
        # Forward (+Z) goes right, the subject's left (+X) is up.
        return np.stack([z, -x, y], -1)
    a = np.deg2rad(VIEWS[view])
    return np.stack([x * np.cos(a) + z * np.sin(a), -y, z * np.cos(a) - x * np.sin(a)], -1)


class Board:
    """One column per clip, one row per view. No per-track recentering."""

    def __init__(self, figures, views, cell=(400, 300), *, fps=30):
        self.fps = fps
        self.figures, self.views, self.cell = figures, views, cell
        self.frames = len(figures[0].points)
        if any(len(f.points) != self.frames for f in figures):
            raise ValueError("synchronize clips before projection")
        w, h = cell
        self.size = w * len(figures), h * len(views)
        coords = [[project(f.points, v) for f in figures] for v in views]
        # One fixed framing per angle and one scale for the full comparison.
        centers = []
        extent = vertical = 0.001
        for row in coords:
            xlo = min(p[..., 0].min() for p in row)
            xhi = max(p[..., 0].max() for p in row)
            bottom = max(0.0, max(p[..., 1].max() for p in row))
            top = min(p[..., 1].min() for p in row)
            centers.append([(xlo + xhi) / 2, (top + bottom) / 2, 0])
            extent = max(extent, xhi - xlo)
            vertical = max(vertical, bottom - top)
        scale = 0.89 * min(w / extent, h / vertical)
        self.coords = []
        for row, centre in zip(coords, centers, strict=True):
            self.coords.append([(p - centre) * scale + [w / 2, h / 2, 0] for p in row])

    def frame(self, number, aa=2):
        width, height = self.size
        w, h = self.cell
        image = Image.new("RGB", (width * aa, height * aa), PAPER)
        draw = ImageDraw.Draw(image)
        stroke = max(1, round(h * 0.011 * aa))
        radius = max(1, round(h * 0.0085 * aa))
        for ri, row in enumerate(self.coords):
            for ci, arr in enumerate(row):
                f = self.figures[ci]
                pt = arr[number]
                xy = np.rint((pt[:, :2] + [ci * w, ri * h]) * aa).astype(int).tolist()
                for a, b in sorted(f.edges, key=lambda e: pt[e[0], 2] + pt[e[1], 2]):
                    draw.line([tuple(xy[a]), tuple(xy[b])], fill=f.colors[b], width=stroke)
                for j in np.argsort(pt[:, 2]):
                    x, y = xy[j]
                    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=f.colors[j])
        if aa > 1:
            image = image.resize(self.size, Image.Resampling.LANCZOS)
        return image


def timed_board(clips, views=tuple(VIEWS), cell=(400, 300), fps=30, human=False):
    if not 1 <= fps <= 240 or min(cell) < 32:
        raise ValueError("invalid output rate or cell size")
    duration = clips[0].duration
    if any(abs(c.duration - duration) > 1e-6 for c in clips):
        raise ValueError("durations must agree; no implicit time warping")
    # Render a half-open interval, plus the terminal sample for a still clip.
    times = np.arange(max(1, int(np.ceil(duration * fps - 1e-8)))) / fps
    return Board([wire(sample(c, times, fps), human) for c in clips], views, cell, fps=fps)


def video(board, path):
    """Silent H.264. Encode to a temporary sibling to avoid leaving broken files."""
    import tempfile

    path = Path(path)
    width, height = board.size
    if path.suffix.lower() != ".mp4" or width % 2 or height % 2:
        raise ValueError("use .mp4 and even frame dimensions")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        out = Path(tmp) / "video.mp4"
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(board.fps),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-crf",
            "18",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            with proc.stdin:
                for n in range(board.frames):
                    proc.stdin.write(board.frame(n).tobytes())
            if proc.wait() != 0:
                raise RuntimeError("FFmpeg failed")
        out.replace(path)
