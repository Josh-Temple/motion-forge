"""Cycle timing summaries of the Spotlight example bundled with FlyGym.

Only non-object arrays from one pinned sample are read. Do not redistribute it.
"""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from motion_forge.gait import cycles

from .corpus import write_rows

REVISION = "a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc"
URL = (
    f"https://raw.githubusercontent.com/NeLy-EPFL/flygym/{REVISION}/"
    "src/flygym_demo/spotlight_data/assets/spotlight_behavior_clip.npz"
)
DIGEST = "6688dcffe1428e88cec0169513f4980abe6e0836ffe467f0ff6da4465db83a09"
LEGS = ("lf", "lm", "lh", "rf", "rm", "rh")
FPS = 330
TRIAL = "20250613-fly1b-012"


def clip_data(path, fetch=False):
    if path.is_file():
        raw = path.read_bytes()
    elif fetch:
        with urlopen(URL, timeout=35) as response:
            raw = response.read(1024 * 1024)
    else:
        raise FileNotFoundError("see research/GAIT.md before downloading the Spotlight example")
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("unexpected FlyGym example, check version and terms")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as writer:
            writer.write(raw)
    with np.load(BytesIO(raw), allow_pickle=False) as clip:
        if (
            clip["experiment_trial"].item() != TRIAL
            or clip["data_fps"].item() != FPS
            or clip["legs"].tolist() != list(LEGS)
            or clip["framerange_in_raw_recording"].tolist() != [1033, 1693]
        ):
            raise ValueError("unexpected experiment, axes or timing")
        tracks = {}
        for key in ("rawpred_egoxyz", "fwdkin_egoxyz"):
            points = clip[key].astype(float)
            if points.shape != (660, 30, 3) or not np.isfinite(points).all():
                raise ValueError("expected 6 legs x 5 landmarks in 3D")
            # Fixed, checked keypoint order. Avoid unpickling object metadata.
            points = points.reshape(660, 6, 5, 3)
            tracks[key] = points[:, :, 4, 0] - points[:, :, 0, 0]
        return tracks


def measure(tracks):
    for key, traces in tracks.items():
        for start, stop in [(0, 660), (0, 330), (330, 660)]:
            for prominence in (0.22, 0.32, 0.42):
                result = cycles(traces[start:stop], FPS, LEGS, (0.05, 0.18), prominence=prominence)
                for limb, stats in result["limbs"].items():
                    yield dict(
                        trial=TRIAL,
                        source=key,
                        start=start,
                        stop=stop,
                        prominence=prominence,
                        leg=limb,
                        **stats,
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(".local/spotlight_behavior_clip.npz"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    write_rows(Path("reports/spotlight.csv"), list(measure(clip_data(args.input, args.fetch))))
