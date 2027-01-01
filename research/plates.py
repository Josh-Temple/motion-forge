"""Check point support timing on the two public BMC walks, without fitting the clocks."""

import argparse
import hashlib
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from motion_forge.kinematics import runs
from motion_forge.metrics import point_support

from .contact_events import RULES
from .corpus import write_rows

REV = "2706e1bac4f6c01c3081a751c6422ed4d061feb0"
BASE = f"https://raw.githubusercontent.com/BMClab/BMC/{REV}/data"
SHA256 = {
    "walk1.forces": "43167df612825006041a8890b8f1d7c370554b3b48685800a4790d6c58537d38",
    "walk1.trc": "95380674f5136cc0f0b07eb987776e6b96852742ee88ecb8550f6f340d33e46f",
    "walk2.forces": "0bec230db9193127a069e3901bd5e3f4bc2f23e6e747a08c2e54c0c39f4072cd",
    "walk2.trc": "9b640ffdc4bbbb061c089a64f108fa61ad86badad93e19147da1205cbcb98527",
}
FPS, RATE = 150, 450
STRIDE = RATE // FPS
SIDES = ("R", "L")


@dataclass
class Walk:
    # Marker centres in metres, [frame, right/left, heel/forefoot, xyz].
    feet: np.ndarray
    # Independent vertical readings [sample, plate] in N, and centre of pressure in XZ.
    fy: np.ndarray
    cop: np.ndarray


def source(folder, name, fetch):
    digest = SHA256[name]
    file = folder / name
    if file.exists():
        raw = file.read_bytes()
    elif fetch:
        with urlopen(f"{BASE}/{name}", timeout=45) as response:
            raw = response.read(1_000_000)
    else:
        raise FileNotFoundError(
            f"{name} missing. See research/PLATES.md before opting into --fetch"
        )
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"{name}: unexpected input version")
    if not file.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as f:
            f.write(raw)
    return raw.decode("utf-8-sig").splitlines()


def parse(trc, force):
    """Read only the published Cortex layouts. Never impute a missing marker."""
    fields = trc[2].split()
    n = int(fields[2])
    if (
        float(fields[0]) != FPS
        or fields[3:5] != ["28", "mm"]
        or len(trc) != n + 6
        or force[0].strip() != "[Force Data]"
        or force[1] != "NumberOfForcePlates=7"
        or force[2] != "SampleRate=450.000000"
        or force[3] != f"NumberOfSamples={n * STRIDE}"
        or len(force) != 5 + n * STRIDE
    ):
        raise ValueError("unexpected BMC units, sampling or duration")
    # The second recording has additional empty virtual marker columns after the physical 28.
    labels = trc[3].split("\t")[2:86:3]
    rows = [r.split("\t") for r in trc[6:]]
    if len(set(labels)) != 28 or any(len(r) < 86 or any(x.strip() for x in r[86:]) for r in rows):
        raise ValueError("unexpected TRC columns")
    times = np.array([r[:2] for r in rows], float)
    if not np.array_equal(times[:, 0], np.arange(n) + 1) or not np.allclose(
        times[:, 1], np.arange(n) / FPS, atol=0.00051, rtol=0
    ):
        raise ValueError("frame number or time origin mismatch")

    def marker(name):
        k = 2 + 3 * labels.index(name)
        p = np.array([r[k : k + 3] for r in rows], float)
        if not np.isfinite(p).all() or (p == 0).all(axis=1).any():
            raise ValueError("missing foot marker")
        return p / 1000

    feet = np.stack(
        [
            np.stack([marker(s + ".Heel"), (marker(s + ".MT1") + marker(s + ".MT5")) / 2], axis=1)
            for s in SIDES
        ],
        axis=1,
    )
    names = ["#Sample"] + [
        f"{key}{k}" for k in range(1, 8) for key in ("FX", "FY", "FZ", "X", "Y", "Z", "MZ")
    ]
    if force[4].split() != names:
        raise ValueError("unexpected force columns")
    data = np.array([r.split() for r in force[5:]], float)
    if (
        data.shape != (n * STRIDE, 50)
        or not np.isfinite(data).all()
        or not np.array_equal(data[:, 0], np.arange(n * STRIDE) + 1)
    ):
        raise ValueError("missing or unordered force samples")
    plates = data[:, 1:].reshape(n * STRIDE, 7, 7)
    return Walk(feet, plates[:, :, 1], plates[:, :, [3, 5]] / 1000)


def read_walk(folder, name, fetch=False):
    return parse(source(folder, name + ".trc", fetch), source(folder, name + ".forces", fetch))


def plate_windows(walk, threshold=20, shift=0):
    """Assign plate events by spatial evidence only. Positive shifts move force later."""
    windows = []
    times = np.arange(len(walk.feet)) * STRIDE
    centers = walk.feet.mean(axis=2)[:, :, [0, 2]]
    for plate, vertical in enumerate(walk.fy.T):
        for a, b in runs(vertical >= threshold):
            a, b = int(a), int(b)
            if (b - a) < 0.15 * RATE:
                continue
            inner = int(np.ceil((b - a) * 0.2))
            ticks = np.arange(a + inner, b - inner)
            aligned = ticks + shift
            use = (aligned >= 0) & (aligned <= times[-1])
            ticks, aligned = ticks[use], aligned[use]
            if not len(ticks):
                raise ValueError("no overlapping observations to identify a foot")
            points = walk.cop[ticks, plate]
            delta = []
            for side in range(2):
                path = np.stack(
                    [np.interp(aligned, times, centers[:, side, d]) for d in range(2)], axis=1
                )
                delta.append(np.linalg.norm(points - path, axis=1))
            medians = np.median(delta, axis=1)
            chosen = int(np.argmin(medians))
            distance = float(medians[chosen])
            gap = float(medians[1 - chosen] - distance)
            share = float((delta[chosen] < delta[1 - chosen]).mean())
            status = "ok"
            if distance > 0.20 or gap < 0.08 or share < 0.8:
                status = "ambiguous"
            elif (
                a == 0
                or b == len(vertical)
                or a + shift < 0.12 * RATE
                or b + shift + 0.12 * RATE > len(vertical)
            ):
                status = "edge"
            windows.append(
                dict(
                    plate=plate + 1,
                    start=a,
                    stop=b,
                    side=SIDES[chosen],
                    distance_m=distance,
                    margin_m=gap,
                    share=share,
                    status=status,
                )
            )
    for x in windows:
        if x["status"] != "ok":
            continue
        # Avoid evaluating one foot on two simultaneous plates as two separate steps.
        if any(
            x is not y
            and y["status"] != "ambiguous"
            and x["side"] == y["side"]
            and min(x["stop"], y["stop"]) > max(x["start"], y["start"])
            for y in windows
        ):
            x["status"] = "split"
    return sorted(windows, key=lambda w: w["start"])


def heel_trough(forefoot, heel, fps):
    """Exploratory walking rule. Extend forefoot onset to a recent low heel trough.

    The inputs are a per-frame forefoot mask and the heel height relative to its
    effective floor. Never use centre of pressure, load or horizontal velocity.
    """
    out = forefoot.copy()
    previous = 0
    before, after = max(1, round(fps * 0.04)), max(1, round(fps * 0.02))
    for start, stop in runs(forefoot):
        lo = max(previous + 1, start - round(fps * 0.1))
        previous = stop
        if lo >= start:
            continue
        trough = lo + int(np.argmin(heel[lo : start + 1]))
        if trough < before or trough + after >= len(heel) or trough >= start:
            continue
        low = heel[trough]
        if (
            low <= 0.01
            and heel[trough - before] - low >= 0.003
            and heel[trough + after] - low >= 0.001
            and low <= heel[trough - 1]
            and low < heel[trough + 1]
        ):
            out[trough:start] = True
    return out


def estimates(feet):
    """All thresholds, offsets and windows are independent of the force traces."""
    y = feet[:, :, :, 1]
    floor = np.percentile(y, 2, axis=0)
    for name, (h, v, t) in RULES.items():
        parts = np.zeros_like(y, dtype=bool)
        for side in range(2):
            for point in range(2):
                parts[:, side, point] = point_support(
                    y[:, side, point],
                    FPS,
                    floor[side, point],
                    clearance=h,
                    vertical_speed=v,
                    min_seconds=t,
                )
        if name == "baseline":
            yield "fore", parts[:, :, 1]
            yield "heel", parts[:, :, 0]
            yield (
                "heel_trough",
                np.stack(
                    [
                        heel_trough(parts[:, side, 1], y[:, side, 0] - floor[side, 0], FPS)
                        for side in range(2)
                    ],
                    axis=1,
                ),
            )
        yield "either_" + name, parts.any(axis=2)


def score(mask, start, stop):
    """Samplewise comparison at 150 Hz. Edges stay on their native clocks."""
    t = np.arange(len(mask)) * STRIDE
    keep = (t >= start - 0.12 * RATE) & (t < stop + 0.12 * RATE)
    ref = (t >= start) & (t < stop)
    counts = dict(
        both=int(np.count_nonzero(keep & mask & ref)),
        extra=int(np.count_nonzero(keep & mask & ~ref)),
        missed=int(np.count_nonzero(keep & ~mask & ref)),
        neither=int(np.count_nonzero(keep & ~mask & ~ref)),
    )
    changes = np.diff(mask.astype(np.int8), prepend=mask[0])
    for name, value, edge in [("onset", 1, start), ("release", -1, stop)]:
        errors = t[keep & (changes == value)] - edge
        matches = errors[abs(errors) <= 0.1 * RATE]
        counts[name + "_ms"] = (
            float(matches[np.argmin(abs(matches))] * 1000 / RATE) if len(matches) else None
        )
        counts[name + "_extra"] = len(errors) - int(bool(len(matches)))
    return counts


def measure(name, walk):
    methods = dict(estimates(walk.feet))
    for threshold in (20, 10, 40):
        for shift in (0, -9, 9):
            for w in plate_windows(walk, threshold, shift):
                item = dict(trial=name, newtons=threshold, shift_ms=int(1000 * shift / RATE), **w)
                if w["status"] != "ok":
                    yield item, None
                    continue
                for method, arr in methods.items():
                    pred = arr[:, SIDES.index(w["side"])]
                    yield (
                        item,
                        dict(method=method, **score(pred, w["start"] + shift, w["stop"] + shift)),
                    )


def aggregate(rows):
    """Pool sample counts within one trial; unmatched edges stay in the report."""
    counts = {k: sum(r[k] for r in rows) for k in ("both", "extra", "missed", "neither")}
    tp, fp, fn = counts["both"], counts["extra"], counts["missed"]
    counts.update(
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
        iou=tp / (tp + fp + fn) if tp + fp + fn else None,
    )
    for edge in ("onset", "release"):
        offsets = [r[edge + "_ms"] for r in rows if r[edge + "_ms"] is not None]
        counts[edge + "_missing"] = len(rows) - len(offsets)
        counts[edge + "_extra"] = sum(r[edge + "_extra"] for r in rows)
        counts[edge + "_bias_ms"] = float(np.mean(offsets)) if offsets else None
        counts[edge + "_mae_ms"] = float(np.mean(np.abs(offsets))) if offsets else None
    return counts


def tables(walks):
    audit, details, summary = [], [], []
    for name, walk in walks.items():
        groups = {}
        for event, result in measure(name, walk):
            if not audit or event != audit[-1]:
                audit.append(event)
            if not result:
                continue
            key = {k: event[k] for k in ("trial", "newtons", "shift_ms")}
            details.append({**key, "plate": event["plate"], "start": event["start"], **result})
            group = (*key.values(), result["method"])
            groups.setdefault(group, []).append(result)
        for (trial, threshold, shift, method), rows in groups.items():
            summary.append(
                dict(
                    trial=trial,
                    newtons=threshold,
                    shift_ms=shift,
                    method=method,
                    events=len(rows),
                    **aggregate(rows),
                )
            )
    return audit, details, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".local/bmc"))
    parser.add_argument("--fetch", action="store_true", help="fetch only missing public BMC files")
    parser.add_argument("--out", type=Path, default=Path("reports"))
    args = parser.parse_args()
    walks = {name: read_walk(args.cache, name, args.fetch) for name in ("walk1", "walk2")}
    audit, details, summary = tables(walks)
    for filename, rows in (("plates", audit), ("plate_edges", details), ("plate_summary", summary)):
        write_rows(args.out / f"{filename}.csv", rows)
        print(filename, len(rows))


if __name__ == "__main__":
    main()
