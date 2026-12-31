"""Conservative swing edits and traceability of the supplementary video."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal
from scipy.spatial.transform import Rotation

from motion_forge import load, save
from motion_forge.authoring import SUPPORTS, generate
from motion_forge.cli import main
from motion_forge.kinematics import Limb
from motion_forge.metrics import infer_contacts, norm, quality
from motion_forge.multiped import example
from motion_forge.rigging import place
from motion_forge.support import Support
from motion_forge.swing import smooth_swing
from research.swing import details


def peaks(c):
    """Independent angle check via SciPy on each frame of each joint."""
    out = []
    for track in c.local.transpose(1, 0, 2):
        r = Rotation.from_quat(track)
        w = r[:-1].inv() * r[1:]
        change = w[:-1].inv() * w[1:]
        out.append((w.magnitude().max() * c.fps, change.magnitude().max() * c.fps**2))
    velocity = norm(np.diff(c.fk()[0], n=2, axis=0)) * c.fps
    return np.column_stack((np.rad2deg(out), velocity.max(axis=0)))


def check_result(c, specs):
    original = c.fk()[0]
    out, audit = smooth_swing(c, specs)
    assert audit["status"] == "smoothed"
    assert len(audit["trials"]) == 8
    selected = audit["trials"][audit["selected"]]
    assert not selected["rejected"] and not selected["increased"]
    assert audit["output"]["leg_accel_deg_s2"] <= 0.95 * audit["input"]["leg_accel_deg_s2"]
    assert np.all(peaks(out) <= peaks(c) + 1e-7)
    pos = out.fk()[0]
    assert_allclose(out.root, c.root, atol=1e-12)
    assert_allclose(pos[[0, -1]], original[[0, -1]], atol=1e-12)
    assert_allclose(c.fk()[0], original, atol=1e-12)
    assert quality(out)["rest_length_error_max_m"] < 1e-10
    assert selected["metrics"]["max_edit_m"] == pytest.approx(norm(pos - original).max())
    assert 0 < selected["metrics"]["max_edit_m"] <= audit["max_edit_m"]
    assert selected["metrics"]["max_edit_deg"] <= 3
    before = infer_contacts(c, c.contacts)
    after = infer_contacts(out, out.contacts)
    for spec in specs:
        k = spec.marker
        assert_array_equal(c.contacts[k], out.contacts[k])
        assert_array_equal(before.contacts[k], after.contacts[k])
        fixed = c.contacts[k] | before.contacts[k]
        ids = spec.limb.indices(c.rig)
        assert_allclose(out.local[fixed][:, ids], c.local[fixed][:, ids], atol=1e-12)
        for name in (k, *spec.sole):
            j = c.rig.index(name)
            assert_allclose(pos[fixed, j], original[fixed, j], atol=1e-12)
            assert pos[:, j, 1].min() >= -1e-8
    assert c.sources == out.sources and len(out) == len(c) and out.fps == c.fps
    json.dumps(audit, allow_nan=False)
    return out, audit


@pytest.mark.parametrize("action", ["run_brake", "jump_land", "stumble"])
def test_swing_holds_stances_and_respects_each_joint_peak(action):
    c = generate(action)
    out, audit = check_result(c, SUPPORTS)
    start = c.rig.index("Spine")
    assert_allclose(out.fk()[0][:, start:], c.fk()[0][:, start:], atol=1e-12)
    assert any(trial["rejected"] for trial in audit["trials"])


@pytest.mark.parametrize("pairs", [2, 3])
def test_support_chains_with_end_sites(pairs):
    c = example(pairs)
    specs = [Support(Limb(k[:-3] + "Base", k[:-3] + "Hinge", k), k) for k in c.contacts]
    check_result(c, specs)


def test_rotation_double_cover_and_global_heading():
    c = generate("stumble")
    out, audit = smooth_swing(c, SUPPORTS)
    transformed = place(c, yaw=0.7, origin=(-2, 3))
    transformed.local[::2] *= -1
    result, decision = smooth_swing(transformed, SUPPORTS)
    assert decision["selected"] == audit["selected"]
    assert_allclose(result.fk()[0], place(out, yaw=0.7, origin=(-2, 3)).fk()[0], atol=1e-10)


def test_failed_proposals_and_trivial_inputs_are_retained():
    c = generate("walk_stop")
    for clip, limit, status in (
        (c, 0.0, "kept_input"),
        (c.crop(0, 2), None, "insufficient_motion"),
        (c.crop(0, 1), None, "insufficient_motion"),
        (generate("sit_rise"), None, "no_swing"),
        (generate("carry"), None, "kept_input"),
    ):
        out, audit = smooth_swing(clip, SUPPORTS, max_edit=limit)
        assert audit["input"] == audit["output"] and audit["selected"] is None
        assert audit["status"] == status
        assert_allclose(clip.local, out.local, atol=1e-12)
        assert not np.shares_memory(out.local, clip.local)
        if len(clip) < 3:
            assert audit["input"]["leg_accel_deg_s2"] is None
        if status == "kept_input":
            assert all(t["rejected"] for t in audit["trials"])


def test_reject_unsafe_assumptions_and_degenerate_geometry():
    c = generate("jump_land")
    wrong = replace(SUPPORTS[0], sole=("RightFoot",))
    for specs in ((), SUPPORTS[:1], SUPPORTS * 2, (wrong, SUPPORTS[1])):
        with pytest.raises(ValueError):
            smooth_swing(c, specs)
    for kw in ({"max_edit": -1}, {"floor": np.nan}, {"max_edit": np.inf}):
        with pytest.raises(ValueError):
            smooth_swing(c, SUPPORTS, **kw)
    c.rig.offsets[c.rig.index("LeftLeg")] = 0
    with pytest.raises(ValueError, match="zero-length"):
        smooth_swing(c, SUPPORTS)


def test_swing_cli_explicit_chains_and_separate_audit(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as done:
        main(["swing", "--help"])
    assert done.value.code == 0 and "2%" in capsys.readouterr().out
    save(generate("run_brake"), "before.json")
    args = ["swing", "before.json", "-o", "after.json", "--audit", "chosen.json"]
    for side in ("Left", "Right"):
        args += [
            "--leg",
            *[side + x for x in ("UpLeg", "Leg", "Foot", "ToeBase", "Heel", "ToeBase__end")],
        ]
    main(args)
    audit = json.loads(Path("chosen.json").read_text())
    assert audit["status"] == "smoothed"
    metrics = audit["trials"][audit["selected"]]["metrics"]
    assert (metrics["max_edit_frame"], metrics["max_edit_joint"]) == (33, "LeftLeg")
    assert metrics["changed_frames"] == 3
    assert audit["output"]["accel_deg_s2"] == pytest.approx(
        quality(load("after.json"))["angular_accel_peak_deg_s2"]
    )
    for extra in (["--audit", "before.json"], ["-o", "before.json"], ["--mannequin"]):
        with pytest.raises(SystemExit):
            main(args + extra)
    assert load("before.json").meta["history"] == ["generated from authored score"]


def test_knee_details_match_the_peak_frame():
    recorded = json.loads(Path("reports/knee_detail.json").read_text())
    for a, b in zip(recorded, details(), strict=True):
        assert a["action"] == b["action"] and a["frame"] == b["frame"]
        assert a["joint"] == b["joint"] and a["source_frame"] == b["source_frame"]
        assert_allclose(a["side_mm"], b["side_mm"], atol=1.1e-5)
        assert a["offset_mm"] == pytest.approx(b["offset_mm"], abs=1.1e-5)
        assert_allclose(b["side_mm"][0][1], [0.0, 0.0])
