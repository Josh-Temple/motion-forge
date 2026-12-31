"""Make one native Blender library, reopen in a second process, verify, then deliver."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from motion_forge import load, save
from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.metrics import norm
from motion_forge.swing import smooth_swing

from .corpus import write_rows


def swing_inputs(directory):
    """Keep BVH intermediates outside the repository, retain their source-space edits."""
    edits, marks = {}, {}
    for action in ACTIONS:
        original = generate(action)
        out, audit = smooth_swing(original, SUPPORTS)
        if audit["status"] != "smoothed":
            continue
        path = directory / (action + "_swing.bvh")
        save(out, path)
        selected = audit["trials"][audit["selected"]]["metrics"]
        peak = dict(frame=1 + selected["max_edit_frame"], joint=selected["max_edit_joint"])
        marks[action] = marks[path.stem] = peak
        edits[path] = (original, out)
    return edits, marks


def verify_edit(inputs, sample, reference, peak):
    """Check the *change* after re-opening, including the peak's exact frame and joint."""
    original, out = inputs
    labels = sample["names"]
    if reference["names"] != labels:
        raise ValueError("joint ordering changed between paired actions")
    ids = [original.rig.index(k) for k in labels]
    expected = (out.fk()[0] - original.fk()[0])[:, ids] * 1000
    saved, base = np.asarray(sample["xyz"]), np.asarray(reference["xyz"])
    if saved.shape != expected.shape or base.shape != expected.shape:
        raise ValueError("frame or joint count differs in paired actions")
    observed = (saved - base)[:, :, [0, 2, 1]] * [1000, 1000, -1000]
    frame, joint = peak["frame"] - 1, labels.index(peak["joint"])
    if not 0 <= frame < len(original) or not np.isfinite(observed).all():
        raise ValueError("invalid marker or coordinates in paired actions")
    error = float(norm(observed - expected).max())
    value = float(norm(observed[frame, joint]))
    if error > 0.01 or norm(observed).max() - value > 0.01:
        raise ValueError("paired joint displacement differs by more than 0.01 mm")
    return dict(
        frame_1=peak["frame"],
        joint=peak["joint"],
        planned_mm=float(norm(expected[frame, joint])),
        reopened_mm=value,
        vector_error_max_mm=error,
    )


def library(output, report, *, swing=False):
    if output.exists() or output.suffix.lower() != ".blend":
        raise ValueError("choose a new .blend output")
    if report and report.resolve() == output.resolve():
        raise ValueError("library and report require separate destinations")
    inputs = [Path("assets", name + ".bvh") for name in ACTIONS]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        edits, marks = swing_inputs(tmp) if swing else ({}, {})
        inputs.extend(edits)
        inputs.append(Path("assets/sequence.bvh"))
        marker_file = tmp / "marks.json"
        marker_file.write_text(json.dumps(marks), encoding="utf-8")
        blend = tmp / "motion-forge.blend"
        common = [
            "blender",
            "--background",
            "--threads",
            "2",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
        ]
        for options, args in (([], ["--blend", blend]), ([blend], ["--audit", tmp])):
            run = subprocess.run(
                [
                    *common,
                    *options,
                    "--python",
                    "examples/blender_library.py",
                    "--",
                    *args,
                    "--marks",
                    marker_file,
                    *inputs,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if run.returncode:
                raise RuntimeError(run.stdout)
        rows = []
        for path in inputs:
            c = load(path)
            sample = json.loads((tmp / (path.stem + ".json")).read_text())
            labels = sample["names"]
            if set(labels) != set(c.rig.names) - set(c.rig.ends):
                raise ValueError(f"incompatible joints in {path.name}")
            np.testing.assert_allclose(sample["fps"], c.fps, rtol=1e-6)
            pos = c.fk()[0][:, [c.rig.index(k) for k in labels]]
            expected = pos[:, :, [0, 2, 1]] * [1, -1, 1]
            np.testing.assert_allclose(sample["xyz"], expected, rtol=0, atol=1e-4)
            error = float(np.max(np.abs(sample["xyz"] - expected)))
            rows.append(dict(action=path.stem, frames=len(c), joints=len(labels), max_abs_m=error))
            if swing:
                fields = ("frame_1", "joint", "planned_mm", "reopened_mm", "vector_error_max_mm")
                rows[-1].update(dict.fromkeys(fields))
                if path in edits:
                    base = path.stem.removesuffix("_swing")
                    reference = json.loads((tmp / (base + ".json")).read_text())
                    rows[-1].update(verify_edit(edits[path], sample, reference, marks[path.stem]))
        if report:
            write_rows(report, rows)
        with blend.open("rb") as source, output.open("xb") as dest:
            shutil.copyfileobj(source, dest)
        print(
            f"{len(rows)} actions checked. Worst component error {max(r['max_abs_m'] for r in rows):.4g} m"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--swing",
        action="store_true",
        help="include accepted swing edits and mark peak displacement in each pair",
    )
    args = parser.parse_args()
    library(args.output, args.report, swing=args.swing)
