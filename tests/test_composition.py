import json

import numpy as np
import pytest

from examples.carry_sequence import build
from motion_forge import load, save
from motion_forge.authoring import generate
from motion_forge.cli import main
from motion_forge.timeline import match_overlap


def test_match_recovers_common_subsequence_and_unknown_masks():
    clip = generate("carry")
    a, b = clip.crop(0, 90), clip.crop(55, 175)
    plan = match_overlap(a, b, 0.3, head=0.52)
    assert plan["head_frames"] == 17 and plan["tail_frames"] == 0
    assert plan["contact_mismatch"] == 0.0
    assert plan["position_rms_m"] < 1e-8
    assert plan["velocity_rms_m_s"] < 1e-8
    b.contacts = {}
    assert match_overlap(a, b, joints=["Hips"])["contact_mismatch"] is None
    for options in ({"head": -1}, {"tail": -0.1}, {"joints": []}, {"seconds": 20}):
        with pytest.raises(ValueError):
            match_overlap(a, b, **options)


def test_matching_is_opt_in(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    a, b = generate("stumble"), generate("weary")
    save(a, "a.json")
    save(b, "b.json")
    main(["match", "a.json", "b.json", "--max-head", ".8", "--overlap", ".5", "-o", "plan.json"])
    plan = json.loads((tmp_path / "plan.json").read_text())
    assert plan["head_frames"] == 42
    main(["join", "a.json", "b.json", "--skip-head", "42", "--overlap", ".5", "-o", "c.json"])
    assert len(load("c.json")) == len(a) + len(b) - 72
    main(["join", "a.json", "b.json", "--overlap", ".5", "-o", "full.json"])
    assert len(load("full.json")) == len(a) + len(b) - 30


def test_pickup_carry_and_stop():
    base, final, report = build()
    assert len(base) == len(final) == 513
    assert len(final.sources) == 3
    # The unrestrained arm swing varies with the walking style. Test the
    # effect of maintaining the grip rather than the size of that swing.
    assert (
        report["baseline"]["max_grip_error_m"]
        > 10 * report["before_final_grip"]["max_grip_error_m"]
    )
    assert 0.005 < report["before_final_grip"]["max_grip_error_m"] < 0.01
    checked = report["final"]
    assert checked["max_grip_error_m"] < 1e-7
    assert checked["root_end_m_s"] < 0.02
    assert checked["slide_mean_m_s"] < 1e-7
    assert checked["angle_step_max_deg"] < 6
    assert all(m["velocity_change_max_m_s"] < 0.7 for m in checked["joins"])
    saved = load("assets/sequence.bvh")
    ids = [saved.rig.index(k) for k in final.rig.names]
    np.testing.assert_allclose(saved.fk()[0][:, ids], final.fk()[0], rtol=0, atol=1e-8)
