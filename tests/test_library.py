"""Offline checks of paired Blender displacements. No Blender required."""

import csv
from pathlib import Path

import numpy as np
import pytest

from motion_forge.authoring import SUPPORTS, generate
from motion_forge.swing import smooth_swing
from research.library import verify_edit


def test_peak_marker_and_delta_axes():
    c = generate("run_brake")
    out, _ = smooth_swing(c, SUPPORTS)

    def audit(clip):
        names = [k for k in clip.rig.names if k not in clip.rig.ends]
        xyz = clip.fk()[0][:, [clip.rig.index(k) for k in names]]
        return dict(names=names, xyz=xyz[:, :, [0, 2, 1]] * [1, -1, 1])

    reference = audit(c)
    saved = audit(out)
    peak = dict(frame=34, joint="LeftLeg")
    r = verify_edit((c, out), saved, reference, peak)
    assert r["vector_error_max_mm"] < 1e-9 and abs(r["reopened_mm"] - 3.59068) < 1e-5
    for frame in (0, 33, 35):
        with pytest.raises(ValueError):
            verify_edit((c, out), saved, reference, dict(frame=frame, joint="LeftLeg"))
    saved["xyz"][20, 0, 1] += 0.00002
    with pytest.raises(ValueError):
        verify_edit((c, out), saved, reference, peak)


def test_library_report_includes_only_accepted_variants():
    def read(name):
        with Path("reports", name + ".csv").open(encoding="utf-8") as f:
            return list(csv.DictReader(f))

    swing = {r["action"]: r for r in read("swing") if float(r["fps"]) == 60}
    base = read("library")
    expanded = read("library_swing")
    assert expanded[-1]["action"] == "sequence"
    ids = {r["action"] for r in base}
    for row in expanded:
        name = row["action"]
        if name in ids:
            assert row["joint"] == "" and not row["frame_1"]
            continue
        source = name.removesuffix("_swing")
        assert source in ids and swing[source]["method"] == "smoothed"
        assert 1 <= int(row["frame_1"]) <= int(row["frames"])
        assert float(row["vector_error_max_mm"]) < 0.01
        assert float(row["planned_mm"]) == pytest.approx(
            float(swing[source]["max_edit_m"]) * 1000, abs=1.1e-5
        )
        assert np.isclose(float(row["planned_mm"]), float(row["reopened_mm"]), rtol=0, atol=0.01)
    variants = {k + "_swing" for k in ids if k in swing and swing[k]["method"] == "smoothed"}
    assert {r["action"] for r in expanded} == ids | variants
