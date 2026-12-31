"""Make one native Blender library, reopen in a second process, verify, then deliver."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from motion_forge import load
from motion_forge.authoring import ACTIONS

from .corpus import write_rows


def library(output, report):
    if output.exists() or output.suffix.lower() != ".blend":
        raise ValueError("choose a new .blend output")
    inputs = [Path("assets", name + ".bvh") for name in [*ACTIONS, "sequence"]]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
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
    args = parser.parse_args()
    library(args.output, args.report)
