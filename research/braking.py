"""Out-of-selection running checks following research/BRAKING.md."""

import argparse
import csv
from dataclasses import replace
from pathlib import Path

from motion_forge import load
from motion_forge.authoring import generate
from motion_forge.catalog import search
from motion_forge.metrics import braking

from .corpus import inputs, write_rows


def records():
    path = Path(__file__).with_suffix(".csv")
    with path.open(encoding="utf-8", newline="") as f:
        trials = list(csv.DictReader(f))
    rows = search() + trials
    if len({r["sha256"] for r in rows}) != len(rows):
        raise ValueError("repeated study files")
    if {r["take"].split("_")[0] for r in trials} & {r["take"].split("_")[0] for r in search()}:
        raise ValueError("overlapping subject numbers")
    return trials


def results(cache, fetch):
    for row in records():
        path, _ = inputs(row, cache, fetch=fetch)
        raw = load(path, scale=0.0254 / 0.45)
        if abs(raw.fps - 120) > 0.01 or len(raw.rig) != 38:
            raise ValueError("unsupported CMU profile")
        c = replace(raw.crop(1, len(raw)), fps=120.0)
        yield dict(
            take=row["take"], stop_tag=int(row["stop_tag"]), frames=len(c), fps=c.fps, **braking(c)
        )
    for stage in ("block", "final"):
        c = generate("run_brake", stage=stage)
        yield dict(take=stage, stop_tag=None, frames=len(c), fps=c.fps, **braking(c))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=Path(".local/braking"))
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    write_rows(Path("reports/braking.csv"), list(results(args.cache, args.fetch)))
