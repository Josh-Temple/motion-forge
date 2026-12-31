"""Opt-in interoperability check on one CC BY 4.0 100STYLE example."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np

from motion_forge import load
from motion_forge.bvh import dumps, loads
from motion_forge.metrics import infer_contacts, quality

SOURCE = (
    "https://raw.githubusercontent.com/ianxmason/local-phases/"
    "f779488480182ba756db691c607893a8db558605/data-labelling/Unity/Assets/Data/Swimming_FW.bvh"
)
SHA = "9dd3121a58cc822e10ee5266bded51c9cf0707722c7f3194e06397a6a8eab3d0"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path(".local/Swimming_FW.bvh"))
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if not args.input.exists() and args.fetch:
        with urllib.request.urlopen(SOURCE, timeout=60) as response:
            data = response.read(6000000)
        if hashlib.sha256(data).hexdigest() != SHA:
            raise ValueError("unexpected example")
        args.input.parent.mkdir(parents=True, exist_ok=True)
        with args.input.open("xb") as f:
            f.write(data)
    if hashlib.sha256(args.input.read_bytes()).hexdigest() != SHA:
        raise ValueError("bad checksum")
    c = load(args.input, scale=0.01)
    points = c.fk()[0]
    back = loads(dumps(c))
    drift = float(abs(points - back.fk()[0]).max())
    if drift > 1e-7:
        raise ValueError("roundtrip error")
    markers = ["LeftToe", "RightToe"]
    floor = float(np.percentile(points[:, [c.rig.index(k) for k in markers], 1], 2))
    c = infer_contacts(c, markers, floor)
    record = {
        "url": SOURCE,
        "sha256": SHA,
        "attribution": "100STYLE • Mason, Starke & Komura (2022)",
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "changes": "Assume cm, convert to m, estimate contacts, evaluate FK roundtrip. Summary only.",
        "joints": len(c.rig) - len(c.rig.ends),
        "ends": len(c.rig.ends),
        "roundtrip_max_m": drift,
        **quality(c, floor=floor),
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/100style.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
