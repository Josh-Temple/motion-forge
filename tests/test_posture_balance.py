import csv
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge.metrics import segment_distance
from research.posture_balance import candidates, edits


def test_segment_distance_interior_skew_parallel_end_and_overlap():
    a = [-1, 0, 0]
    b = [1, 0, 0]
    c = np.array([[0, -1, 0], [0, -1, 3], [0, 1, 0], [2, 2, 0], [0, 0, 0], [3, 0, 0], [2, 0, 0]])
    d = np.array([[0, 2, 0], [0, 1, 3], [1, 1, 0], [4, 4, 0], [2, 0, 0], [3, 0, 0], [3, 0, 0]])
    expected = [0, 3, 1, 5**0.5, 0, 2, 1]
    for p, q, r, s in [(a, b, c, d), (d, c, b, a), (b, a, c, d)]:
        assert_allclose(segment_distance(p, q, r, s), expected, atol=1e-12)
    assert segment_distance(a, a, b, b) == 2
    assert segment_distance(a, b, [0, 0, 0], [0, 0, 0]) == 0
    with pytest.raises(ValueError):
        segment_distance([0, 0], [1, 1], [0, 1], [1, 0])


def test_segment_distance_matches_closest_with_bounded_parameters():
    from scipy.optimize import lsq_linear

    rng = np.random.default_rng(1267)
    pts = rng.normal(size=(4, 80, 3))
    expected = [
        lsq_linear(np.stack([b - a, c - d], axis=1), c - a, bounds=(0, 1), method="bvls").cost
        for a, b, c, d in pts.transpose(1, 0, 2)
    ]
    assert_allclose(segment_distance(*pts), np.sqrt(2 * np.array(expected)), atol=1e-10)


def test_second_pass_keeps_rejected_seating_rows_and_all_ten_trials():
    with Path("reports/posture_balance.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    for action, count, valid in [("sit_rise", 32, 0), ("notice_turn", 18, 4)]:
        batch = [r for r in rows if r["action"] == action]
        assert len(list(candidates(action))) == len(batch) == count
        assert sum(not r["flags"] for r in batch) == valid
        (picked,) = (r for r in batch if r["selected"] == "1")
        if valid:
            assert picked["version"] == "distributed"
            assert not picked["flags"] and float(picked["head_shoulder_yaw_max_deg"]) < 60
        else:
            assert picked["version"] == "original"
            assert all("wrist_knee" in r["flags"] for r in batch[2:])
    with Path("reports/posture_reference.csv").open(encoding="utf8") as f:
        refs = list(csv.DictReader(f))
    assert len({r["take"] for r in refs}) == 10
    assert all(r["frames"] == r["valid_yaw_frames"] for r in refs)
    assert list(edits("notice_turn", 45, 0.6, 25, 0, 0)) == [
        ("Chest", "Y", 25, 19, 55, 92),
        ("Neck", "Y", 10, 19, 55, 92),
        ("Head", "Y", 10, 19, 55, 92),
    ]


def test_final_postures_match_the_reproducible_recipes():
    import json

    from research.posture_balance import read_bounds, run, sideways

    bounds = read_bounds()
    expected = json.loads(Path("examples/posture.json").read_text("utf-8"))
    seat, keys, clips = sideways(bounds)
    assert len(seat) == 30 and sum(not r["flags"] for r in seat) == 17
    (picked,) = (r for r in seat if r["selected"])
    assert 0.14 < picked["wrist_knee_min_m"] < 0.141 and picked["side_deg"] == 4
    assert picked["arm_leg_min_m"] > 0.0628 and picked["head_chest_max_deg"] < 40
    assert picked["wrist_span_m"] < 1.01 * picked["base_wrist_span_m"]
    assert [list(t) for t in keys] == expected["sit_rise"]
    for a, b in zip(clips[0].contacts.values(), clips[-1].contacts.values(), strict=True):
        assert np.array_equal(a, b)
    turns, keys, _ = run("notice_turn", bounds)
    assert [list(t) for t in keys] == expected["notice_turn"]
    (picked,) = (r for r in turns if r["selected"])
    assert 0.05 < picked["head_lead_s"] < 0.1
    assert 174 < picked["head_yaw_span_deg"] < 175


def test_kit_is_restricted_to_authored_material(tmp_path, monkeypatch):
    from zipfile import ZipFile

    from research import posture_kit

    monkeypatch.setattr(posture_kit, "verify_board", lambda *_: None)
    p = tmp_path / "test.zip"
    posture_kit.package(p)
    with ZipFile(p, "a") as archive:
        assert len(archive.namelist()) == 9
        archive.writestr("unexpected.csv", b"no")
    with pytest.raises(ValueError, match="unexpected"):
        posture_kit.verify(p)
    with pytest.raises(ValueError, match="new ZIP"):
        posture_kit.package(p)
