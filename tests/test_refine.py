import json

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal

from motion_forge import load, save
from motion_forge.authoring import SUPPORTS, generate
from motion_forge.cli import main
from motion_forge.kinematics import Limb
from motion_forge.metrics import quality
from motion_forge.multiped import example
from motion_forge.refine import refine
from motion_forge.support import Support
from motion_forge.timeline import stride


def test_repairs_and_audit_are_consistent():
    source = stride(generate("walk_stop"), 0.85)
    baseline = source.fk()[0]
    out, audit = refine(source, SUPPORTS)
    assert audit["status"] == "repaired"
    assert not audit["trials"][audit["selected"]]["rejected"]
    assert audit["input"]["slide_mean_m_s"] > 0.1
    assert audit["output"]["slide_mean_m_s"] == pytest.approx(quality(out)["slide_mean_m_s"])
    assert audit["output"]["slide_mean_m_s"] < 1e-7
    for key in ("velocity_change_max_m_s", "root_accel_peak_m_s2", "angular_peak_deg_s"):
        assert audit["output"][key] <= audit["input"][key] * 1.05 + 1e-7
    assert audit["output"]["max_edit_m"] <= audit["max_edit_m"]
    assert_allclose(source.fk()[0], baseline)
    assert_array_equal(source.root[:, [0, 2]], out.root[:, [0, 2]])
    assert source.sources == out.sources
    for k in source.contacts:
        assert_array_equal(source.contacts[k], out.contacts[k])
    json.dumps(audit, allow_nan=False)


def test_rejects_sliding_fix_with_new_peaks():
    source = generate("walk_stop", stage="block")
    out, audit = refine(source, SUPPORTS, max_edit=0.0)
    assert audit["status"] == "kept_input" and audit["selected"] is None
    assert audit["input"] == audit["output"]
    assert len(audit["trials"]) == 6
    assert all("max_edit_m" in t["rejected"] for t in audit["trials"])
    assert any("angular_peak_deg_s" in t["rejected"] for t in audit["trials"])
    assert_allclose(out.local, source.local)
    out.local[0, 0] = [1, 0, 0, 0]
    assert not np.array_equal(out.local, source.local)


def test_skip_controls_and_bad_annotations():
    c = generate("jump_land")
    assert refine(c, SUPPORTS)[1]["status"] == "already_stationary"
    assert refine(c.crop(0, 2), SUPPORTS)[1]["status"] == "insufficient_samples"
    for k in c.contacts:
        c.contacts[k][:] = False
    assert refine(c, SUPPORTS)[1]["input"]["slide_mean_m_s"] is None
    for specs in [SUPPORTS * 2, SUPPORTS[:1], ()]:
        with pytest.raises(ValueError):
            refine(c, specs)
    with pytest.raises(ValueError):
        refine(c, SUPPORTS, max_growth=-0.02)


@pytest.mark.parametrize("pairs", [2, 3])
def test_independent_end_site_supports(pairs):
    c = stride(example(pairs), 0.85)
    specs = [Support(Limb(k[:-3] + "Base", k[:-3] + "Hinge", k), k) for k in c.contacts]
    out, audit = refine(c, specs)
    assert audit["status"] == "repaired"
    assert quality(out)["slide_mean_m_s"] < 1e-7


def test_cli_requires_explicit_estimation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    save(generate("walk_stop", stage="block"), "raw.bvh")
    args = ["refine", "raw.bvh", "--mannequin", "-o", "output.json"]
    with pytest.raises(SystemExit):
        main(args)
    with pytest.raises(SystemExit):
        main([*args, "--estimate-missing", "--audit", "./raw.bvh"])
    main([*args, "--estimate-missing", "--audit", "decision.json"])
    row = json.loads((tmp_path / "decision.json").read_text())
    assert "estimated" in row["contact_method"]
    assert load("output.json").meta["contacts"] == row["contact_method"]


def test_small_resampling_error_never_rewrites_the_swing():
    from motion_forge.timeline import retime

    c = retime(generate("walk_stop"), fps=24)
    out, audit = refine(c, SUPPORTS)
    assert audit["status"] == "repaired"
    assert audit["trials"][audit["selected"]]["settings"]["preserve_swing"]
    assert audit["output"]["max_edit_m"] < 5e-4
    assert quality(out)["slide_mean_m_s"] < 1e-7


def test_rejects_all_when_a_longer_stride_has_large_velocity_changes():
    c = stride(generate("walk_stop"), 1.15)
    out, audit = refine(c, SUPPORTS)
    assert audit["status"] == "kept_input"
    assert all("velocity_change_max_m_s" in row["rejected"] for row in audit["trials"])
    assert_allclose(c.fk()[0], out.fk()[0])
