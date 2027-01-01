"""Reproduce the two supported 60 Hz joins from the study. Store only changed channels."""

import argparse
import csv
import io
import json
from pathlib import Path

import numpy as np

from motion_forge import bvh
from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.composition import _heading, _level_heels, short_swings
from motion_forge.kinematics import runs
from motion_forge.metrics import transition
from motion_forge.support import stabilize
from motion_forge.timeline import join

DIRECTORY = Path("viewer/pairs")
SCALE = 100_000_000  # metres for translations, degrees for rotations


def samples(text):
    return np.loadtxt(io.StringIO(text.split("Frame Time: ")[1].split("\n", 1)[1]))


def compact(reference, target):
    """Channel, source-time start and absolute replacements scaled by 1e8."""
    changes = []
    for i in range(reference.shape[1]):
        changed = np.abs(target[:, i] - reference[:, i]) > 0.5 / SCALE
        for first, stop in runs(changed):
            values = np.rint(target[first:stop, i] * SCALE).astype(np.int64)
            changes.append([i, int(first), values.tolist()])
    return changes


def expand(reference, changes):
    out = reference.copy()
    for channel, start, values in changes:
        out[start : start + len(values), channel] = np.asarray(values) / SCALE
    return out


def chosen_rows():
    groups = {(a, b): [] for a in ACTIONS for b in ACTIONS if a != b}
    with Path("reports/sequence_pairs.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            groups[row["left"], row["right"]].append(row)
    for key, rows in groups.items():
        selected = [r for r in rows if r["chosen"] == "True"]
        if len(selected) != 1 or rows[0]["trial"] != "0" or rows[0]["overlap"] != "18":
            raise ValueError(f"invalid decision for {key}")
        yield key, rows[0], selected[0], len(rows)


def replay(row, clips):
    """Evaluate the recorded choice without searching or changing source timing."""
    a, b = clips[row["left"]], clips[row["right"]]
    n = int(row["overlap"])
    lo, hi = len(a) - n, len(a)
    raw = join(a, b, n / a.fps, yaw=_heading(a), travel=row["travel"])
    if int(row["leveled_samples"]):
        raw, info = _level_heels(raw, lo, hi)
        if info is None or info["joint_samples"] != int(row["leveled_samples"]):
            raise ValueError("heel correction differs from recorded decision")
    result = stabilize(raw, SUPPORTS, window=(lo, hi))
    if len(result) != int(row["frames"]) or result.fps != int(row["fps"]):
        raise ValueError("different duration or sample rate")
    return result


def variant(row, clips, sources):
    a, b = row["left"], row["right"]
    result = replay(row, clips)
    n = int(row["overlap"])
    start = len(clips[a]) - n
    local = transition(result, start, start + n)
    for name, field in (
        ("peak_m_s", "velocity_change_max_m_s"),
        ("angle_deg", "angle_step_max_deg"),
        ("float_m", "float_max_m"),
        ("slide_m_s", "slide_mean_m_s"),
    ):
        np.testing.assert_allclose(local[field], float(row[name]), rtol=1e-7, atol=1e-9)
    if short_swings(result, start, start + n):
        raise ValueError("short swing in an included pair")
    warnings = list(filter(None, row["warnings"].split("|")))
    if local["float_max_m"] > 1e-4:
        warnings.append("support_float")
    if "carry" in (a, b):
        warnings.append("no_prop_constraint_across_actions")
    if row["chosen"] == "True":
        expected = [k.removeprefix("join 1: ") for k in row["flags"].split("|") if k]
        if sorted(expected) != sorted(warnings):
            raise ValueError(f"incomplete warnings in {a}, {b}")
    ref = np.concatenate([sources[a][:-n], sources[b]])
    target = samples(bvh.dumps(result))
    changes = compact(ref, target)
    np.testing.assert_allclose(expand(ref, changes), target, atol=0.501 / SCALE, rtol=0)
    return dict(
        frames=len(result),
        overlap=n,
        travel=row["travel"],
        heel=bool(int(row["leveled_samples"])),
        peak=round(local["velocity_change_max_m_s"], 6),
        at=local["velocity_change_frame"],
        joint=local["velocity_change_joint"],
        angle=round(local["angle_step_max_deg"], 5),
        floating=round(local["float_max_m"] * 1000, 6),
        warnings=warnings,
        tracks={k: runs(v).tolist() for k, v in result.contacts.items()},
        patch=changes,
    )


def build():
    clips = {name: generate(name) for name in ACTIONS}
    sources = {name: samples(Path("assets", name + ".bvh").read_text("utf-8")) for name in ACTIONS}
    groups = {name: {} for name in ACTIONS}
    for (first, second), base, selected, count in chosen_rows():
        variants = [variant(base, clips, sources)]
        if base is not selected:
            variants.append(variant(selected, clips, sources))
        groups[first][second] = dict(trials=count, variants=variants)
    return groups


def dump(group):
    """One line per successor so generated artifacts can be checked separately."""
    return (
        "{\n"
        + ",\n".join(
            json.dumps(key) + ":" + json.dumps(data, allow_nan=False, separators=(",", ":"))
            for key, data in group.items()
        )
        + "\n}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="compare existing files without writing"
    )
    args = parser.parse_args()
    groups = build()
    if not args.check:
        DIRECTORY.mkdir(exist_ok=True)
    for name, data in groups.items():
        path = DIRECTORY / f"{name}.json"
        if args.check:
            if path.read_text("utf-8") != dump(data):
                raise ValueError(f"stale pair data at {path}")
        else:
            path.write_text(dump(data), "utf-8")
    print(
        sum(len(d) for d in groups.values()),
        "ordered pairs,",
        sum(len(item["variants"]) for group in groups.values() for item in group.values()),
        "distinct joins",
    )


if __name__ == "__main__":
    main()
