import json

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge import Clip, Rig, load, save
from motion_forge.authoring import generate
from motion_forge.cli import main
from motion_forge.kinematics import Limb
from motion_forge.metrics import quality, transition
from motion_forge.support import Support, stabilize
from motion_forge.timeline import join, stride
from research.edits import SUPPORTS


@pytest.mark.parametrize("name", ["carry", "walk_stop", "sidestep", "jump_land", "stumble"])
def test_regularized_swing_and_sole_clearance(name):
    c = generate(name, stage="block")
    before = c.fk()[0]
    out = stabilize(c, SUPPORTS)
    assert_allclose(c.fk()[0], before)
    assert_allclose(out.root[:, [0, 2]], c.root[:, [0, 2]])
    assert np.max(c.root[:, 1] - out.root[:, 1]) <= 0.100001
    assert quality(out)["slide_mean_m_s"] < 1e-7
    assert quality(out)["rest_length_error_max_m"] < 1e-10
    xyz = out.fk()[0]
    for support in SUPPORTS:
        for k in (support.marker, *support.sole):
            assert xyz[:, c.rig.index(k), 1].min() > -1e-7
        assert np.array_equal(c.contacts[support.marker], out.contacts[support.marker])
    assert_allclose(xyz, stabilize(c, SUPPORTS[::-1]).fk()[0], atol=1e-8)


def test_join_restricts_repair_to_transition_neighbourhood():
    a, b = generate("run_brake"), generate("jump_land")
    c = join(a, b, 0.30)
    window = (len(a) - 18, len(a))
    d = stabilize(c, SUPPORTS, window=window)
    assert_allclose(c.fk()[0][0], d.fk()[0][0], atol=1e-8)
    # Exact airborne and landing motion should survive a transition at the start.
    assert_allclose(c.fk()[0][-90:], d.fk()[0][-90:], atol=1e-8)
    assert transition(d, *window)["slide_mean_m_s"] < 1e-7
    assert transition(c, *window)["slide_mean_m_s"] > 0.01


def test_support_infeasible_and_short_clips():
    rig = Rig(
        ("body", "hip", "knee", "pad"),
        (-1, 0, 1, 2),
        [[0, 1.4, 0], [0, 0, 0], [0, -0.5, 0], [0, -0.5, 0]],
        ends=("pad",),
    )
    support = Support(Limb("hip", "knee", "pad"), "pad")
    for n in (1, 2, 3, 20):
        clip = Clip.still(rig, n)
        clip.contacts["pad"] = np.arange(n) != 1
        fixed = stabilize(clip, [support], max_drop=0.05)
        assert quality(fixed)["float_max_m"] == pytest.approx(0.35)
        assert quality(fixed)["rest_length_error_max_m"] < 1e-9
        if n < 3:
            assert transition(fixed, 0, n)["velocity_change_max_m_s"] is None


def test_support_guardrails():
    c = stride(generate("weary"), 1.15)
    for options in [
        {"max_drop": -0.1},
        {"window": (-2, 3)},
        {"window": (8, 8)},
        {"reserve": 100},
        {"smoothing": float("nan")},
    ]:
        with pytest.raises(ValueError):
            stabilize(c, SUPPORTS, **options)
    for specs in [[], SUPPORTS * 2, [Support(SUPPORTS[0].limb, SUPPORTS[1].marker)]]:
        with pytest.raises(ValueError):
            stabilize(c, specs)
    with pytest.raises(ValueError):
        transition(c, 1, len(c) + 1)
    c.contacts = {}
    with pytest.raises(ValueError):
        stabilize(c, SUPPORTS)


def test_join_and_transition_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    save(generate("pickup"), "a.json")
    save(generate("carry"), "b.json")
    options = []
    for spec in SUPPORTS:
        options += [
            "--stabilize",
            spec.limb.base,
            spec.limb.middle,
            spec.limb.tip,
            spec.marker,
            *spec.sole,
        ]
    main(["join", "a.json", "b.json", "--overlap", ".5", *options, "-o", "joined.json"])
    main(["report", "joined.json", "--transition", "163", "193", "-o", "report.json"])
    report = json.loads((tmp_path / "report.json").read_text())
    section = report["transitions"][0]
    assert section["first"] == 157 and section["last"] == 198
    assert section["velocity_change_max_m_s"] < 0.7
    assert section["slide_mean_m_s"] < 1e-7
    assert len(report["sources"]) == 2
    save(load("b.json"), "no-mask.bvh")
    main(["edit", "no-mask.bvh", *options, "-o", "result.json"])
    assert "estimated" in load("result.json").meta["contacts"]
