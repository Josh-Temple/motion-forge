"""Recompute the installed study report for each fixed window and check recorded values."""

import argparse
from collections import Counter
from pathlib import Path

from motion_forge.catalog import search
from motion_forge.study import compare

from .corpus import CACHE, measured
from .viewer import read


def check(cache):
    rows = {r["take"]: r for r in read("measured")}
    details = {r["take"]: r for r in read("diagnostics") if r["take"]}
    counts = Counter()
    for item in search():
        take = item["take"]
        recorded = {**rows[take], **details[take]}
        recorded["head_lead_s"] = float(recorded["shoulder_peak_s"]) - float(
            recorded["head_peak_s"]
        )
        result = compare(measured(item, cache), item["action"])
        included = item["role"] != "context"
        if included != (take in result["takes"]):
            raise ValueError(f"wrong study membership for {take}")
        for key, info in result["features"].items():
            value = info["value"]
            expected = recorded[key]
            if value is None and expected == "":
                counts["missing"] += 1
                continue
            if value is None or expected == "" or abs(value - float(expected)) > 1.1e-8:
                raise ValueError(f"{take} {key}: {value} disagrees with {expected}")
            counts["values"] += 1
            if included and info["relation"] != "within":
                raise ValueError(f"{take} {key} not in its source range")
        counts[item["role"]] += 1
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    print(check(parser.parse_args().cache))
