"""Reproducible, opt-in access to a small selection of the CMU BVH conversion."""

import argparse
import csv
import hashlib
import re
import urllib.request
from dataclasses import replace
from pathlib import Path

import numpy as np

from motion_forge import load
from motion_forge.catalog import search
from motion_forge.metrics import human_features, infer_contacts, quality
from motion_forge.rigging import place

REV = "09a07f54f3bbb58797325f009282d0b2048a2871"
BASE = f"https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/{REV}/data"
MARKERS = ["LeftToeBase", "RightToeBase"]
CACHE = Path(".local/cmu")


def inputs(row, cache, fetch=False):
    take = row["take"]
    if not re.fullmatch(r"\d{2,3}_\d\d", take):
        raise ValueError("bad take id")
    target = cache / f"{take}.bvh"
    url = f"{BASE}/{int(take.split('_')[0]):03}/{target.name}"
    if target.exists():
        data = target.read_bytes()
    elif fetch:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(12 * 1024 * 1024)
    else:
        raise FileNotFoundError(f"{target} missing. See research/README.md for opt-in fetch.")
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError(f"unexpected contents: {target}. Check source, do not overwrite.")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    return target, url


def measured(row, cache=CACHE):
    """Zero-based, inclusive BVH indices. Index 0 is the inserted T pose."""
    path, url = inputs(row, cache)
    raw = load(path, scale=0.0254 / 0.45)
    if abs(raw.fps - 120) > 0.01 or len(raw.rig) != 38:
        raise ValueError(f"unexpected CMU profile: {path}")
    first, last = int(row["first"]), int(row["last"])
    if first < 1:
        raise ValueError("exclude calibration pose")
    clip = replace(
        raw.crop(first, last + 1),
        fps=120.0,
        sources=[
            {
                **raw.sources[0],
                "url": url,
                "license": "CMU / Hahne READMEFIRST L169-183",
                "sha256": row["sha256"],
                "frames_inclusive": [first, last],
            }
        ],
    )
    pos = clip.fk()[0]
    # Median hip line over first 100 ms. Do not rotate away turns later in the take.
    left = np.median(
        pos[:12, clip.rig.index("LeftUpLeg")] - pos[:12, clip.rig.index("RightUpLeg")], axis=0
    )
    clip = place(clip, np.arctan2(left[2], left[0]))
    floor = float(np.percentile(pos[:, [clip.rig.index(k) for k in MARKERS], 1], 2))
    t = clip.translations.copy()
    t[:, 0, 1] -= floor
    clip = clip.edited(
        f"toe floor {floor}", translations=t, meta={**clip.meta, "floor_offset_m": floor}
    )
    return infer_contacts(clip, MARKERS)


def write_rows(path, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 8) if isinstance(v, float) else v for k, v in row.items()})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["fetch", "analyze"])
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--references-only", action="store_true", help="download only video inputs")
    args = p.parse_args()
    records = search()
    if len({r["sha256"] for r in records}) != len(records):
        raise ValueError("duplicate trials in selection")
    if args.operation == "fetch":
        for row in records:
            if not args.references_only or row["role"] == "reference":
                print(inputs(row, args.cache, True)[0])
        return
    if args.references_only:
        p.error("analyze requires the complete manifest")
    rows = []
    for row in records:
        clip = measured(row, args.cache)
        rows.append(
            {
                **row,
                "floor_offset_m": clip.meta["floor_offset_m"],
                **quality(clip),
                **human_features(clip),
            }
        )
    write_rows(Path("reports/measured.csv"), rows)
    print(f"{len(rows)} verified takes, {sum(r['frames'] for r in rows)} samples")


if __name__ == "__main__":
    main()
