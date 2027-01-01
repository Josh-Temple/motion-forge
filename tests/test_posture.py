import csv
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal

from motion_forge import Clip, Rig, load
from motion_forge.authoring import generate
from motion_forge.cli import main
from motion_forge.posture import rotate_window, weights
from motion_forge.rigging import mirror
from motion_forge.rotation import axis_angle, rotate
from research.posture import apply, windows


def test_window_uses_own_axis_and_preserves_rest_offsets_and_history():
    rest = np.array([[0.0, 0.0, 0.0, 1.0], axis_angle([0, 0, 1], np.pi / 2), [0.0, 0.0, 0.0, 1.0]])
    rig = Rig(
        ["root", "pivot", "tip"], [-1, 0, 1], [[0, 0, 0], [0, 2, 0], [0, 0, 1]], rest, ["tip"]
    )
    c = Clip.still(rig, 15, 30)
    c.local[:, 1] = axis_angle([0, 1, 0], np.pi / 2)
    original = c.to_dict()
    out = rotate_window(c, "pivot", "X", 90, 3, 6, 13)
    p, q = c.fk()
    expected = p[6, 1] + rotate(q[6, 1], [0, -1, 0])
    assert_allclose(out.fk()[0][6, 2], expected, atol=1e-12)
    assert_allclose(out.local[:4], c.local[:4], atol=1e-14)
    assert_allclose(out.local[12:], c.local[12:], atol=1e-14)
    assert_array_equal(out.rig.rest, c.rig.rest)
    assert out.meta["history"][-1]["peak"] == 6
    out.local[0, 0] = 0
    assert c.to_dict() == original


def test_only_support_below_joint_and_inside_changed_interval_is_protected():
    c = generate("walk_stop")
    c.contacts = {"LeftToeBase": np.zeros(len(c), bool)}
    c.contacts["LeftToeBase"][[10, 30]] = True
    rotate_window(c, "LeftUpLeg", "Z", 20, 10, 22, 31)
    c.contacts["LeftToeBase"][25] = True
    with pytest.raises(ValueError, match="LeftToeBase"):
        rotate_window(c, "LeftUpLeg", "Z", 20, 10, 22, 31)
    rotate_window(c, "RightLeg", "X", -15, 10, 22, 31)
    out = rotate_window(c, "LeftToeBase", "X", 10, 10, 22, 31)
    j = c.rig.index("LeftToeBase")
    assert_allclose(out.fk()[0][:, j], c.fk()[0][:, j], atol=1e-13)
    assert_array_equal(c.contacts["LeftToeBase"], out.contacts["LeftToeBase"])


def test_cli_rotation_before_crop_and_mirror_and_order(tmp_path):
    path = tmp_path / "wave.json"
    main(
        [
            "generate",
            "jump_land",
            "--rotate",
            "LeftArm",
            "X",
            "18",
            "30",
            "51",
            "89",
            "--rotate",
            "LeftArm",
            "Z",
            "-12",
            "13",
            "60",
            "110",
            "-o",
            str(path),
        ]
    )
    c = load(path)
    assert c.meta["history"][-1]["axis"] == "Z"
    out = tmp_path / "cut.json"
    main(
        [
            "edit",
            str(path),
            "--crop",
            "41",
            "62",
            "--mirror",
            "--rotate",
            "LeftForeArm",
            "Z",
            "35",
            "20",
            "45",
            "76",
            "-o",
            str(out),
        ]
    )
    keys = [(n, n.replace("Left", "Right")) for n in c.rig.names if n.startswith("Left")]
    expected = mirror(rotate_window(c, "LeftForeArm", "Z", 35, 20, 45, 76).crop(41, 62), keys)
    assert_allclose(load(out).fk()[0], expected.fk()[0], atol=1e-12)
    with pytest.raises(SystemExit):
        main(
            [
                "generate",
                "sit_rise",
                "--rotate",
                "Hips",
                "Y",
                "10",
                "20",
                "44",
                "76",
                "-o",
                str(out),
            ]
        )
    assert_allclose(load(out).fk()[0], expected.fk()[0], atol=1e-12)


@pytest.mark.parametrize("curve", ["linear", "cosine", "quintic"])
def test_asymmetric_weights(curve):
    w = weights(10, 13, 24, curve)
    assert len(w) == 14 and w[0] == w[-1] == 0 and w[3] == 1
    assert np.all(np.diff(w[:4]) > 0) and np.all(np.diff(w[3:]) < 0)


def test_window_rejects_invalid_parameters():
    c = generate("sit_rise")
    for kw in [
        dict(degrees=float("nan")),
        dict(degrees=True),
        dict(degrees=200),
        dict(axis="XY"),
        dict(joint="ghost"),
        dict(joint="Head__end"),
        dict(start=True),
        dict(stop=200),
        dict(peak=0),
        dict(peak=9),
        dict(curve="square"),
    ]:
        args = dict(joint="Head", axis="X", degrees=30, start=0, peak=5, stop=10)
        with pytest.raises(ValueError):
            rotate_window(c, **{**args, **kw})


@pytest.mark.parametrize(
    "action,magnitude,half_s,count", [("sit_rise", 22, 0.6, 46), ("notice_turn", 45, 0.4, 37)]
)
def test_study_examples_preserve_feet_and_root(action, magnitude, half_s, count):
    with Path("reports/posture.csv").open(encoding="utf-8") as file:
        rows = [row for row in csv.DictReader(file) if row["action"] == action]
    assert len(rows) == count
    (picked,) = [row for row in rows if row["selected"] == "1"]
    assert (int(picked["degrees"]), float(picked["half_s"]), picked["curve"]) == (
        magnitude,
        half_s,
        "quintic",
    )
    assert not picked["flags"]
    original = generate(action)
    result = apply(original, windows(action, magnitude, half_s), "quintic")
    assert_array_equal(result.root, original.root)
    j = [original.rig.index(n) for n in original.contacts]
    assert len(j) >= 2
    assert_allclose(result.fk()[0][:, j], original.fk()[0][:, j], atol=1e-12)
    assert_allclose(result.local[[0, -1]], original.local[[0, -1]], atol=1e-14, rtol=0)
