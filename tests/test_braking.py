import json

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge import save
from motion_forge.authoring import Tuning, generate
from motion_forge.cli import main
from motion_forge.metrics import braking
from motion_forge.rigging import place
from motion_forge.timeline import retime
from research.braking import records
from research.elbows import arm_score
from research.viewer import read


def test_deceleration_requires_disjoint_speed_windows_and_preserves_unobserved():
    c = generate("run_brake")
    assert braking(c)["stop_candidate"] is True
    assert braking(generate("walk_stop"))["stop_candidate"] is False
    assert braking(c.crop(0, 29))["stop_candidate"] is None
    assert braking(c.crop(0, 2))["peak_window_m_s"] is None
    steady = c.crop(0, 51)
    steady.translations[:, 0, 2] = np.arange(51) * 0.05
    assert braking(steady)["stop_candidate"] is False
    steady.translations[21:, 0, 2] = 1.0
    assert braking(steady)["stop_candidate"] is True
    assert braking(steady, horizon=0)["slow_start_s"] == pytest.approx(19 / 60)
    for args in ({"low": 2}, {"high": np.nan}, {"window": 0}, {"horizon": -1}):
        with pytest.raises(ValueError):
            braking(c, **args)


def test_braking_invariance_and_rate():
    c = generate("run_brake")
    a = braking(c)
    b = braking(place(c, 1.97, (-15, 9)))
    assert_allclose(list(a.values()), list(b.values()), atol=1e-9)
    d = braking(retime(c, fps=120))
    assert abs(d["slow_start_s"] - a["slow_start_s"]) < 1 / 60
    assert d["window_steps"] == 2 * a["window_steps"]


def test_elbow_options_only_edit_active_forearms_and_do_not_change_control():
    a = generate("run_brake")
    b = arm_score(40, 0.10)
    stable = [i for i, k in enumerate(a.rig.names) if not k.endswith("ForeArm")]
    assert_allclose(a.local[:, stable], b.local[:, stable], atol=1e-10)
    assert_allclose(a.translations, b.translations)
    assert_allclose(a.local[-8:], b.local[-8:])
    assert 110 < braking(b)["elbow_p95_deg"] < 116
    assert braking(a)["elbow_p95_deg"] == pytest.approx(79)
    assert braking(b)["arm_elbow_corr"] < braking(arm_score(40, 0))["arm_elbow_corr"] - 0.3
    with pytest.raises(ValueError):
        Tuning(run_elbow_lag=-0.1)


def test_recorded_extra_trials_and_comparison():
    inputs = records()
    checks = read("braking")
    assert len(inputs) == 19
    assert [r["take"] for r in checks[:-2]] == [r["take"] for r in inputs]
    assert len({r["sha256"] for r in inputs}) == 19
    assert sum(int(r["frames"]) for r in checks[:-2]) == 4262
    for row in checks[-2:]:
        stats = braking(generate("run_brake", stage=row["take"]))
        for k in (
            "fast_centres",
            "opposite_corr",
            "trailing_leg_p95_deg",
            "slow_start_s",
            "elbow_p95_deg",
        ):
            assert float(row[k]) == pytest.approx(stats[k], abs=1e-7)
    arms = read("elbows")
    assert len(arms) == 14
    assert float(arms[11]["wrist_velocity_change_max_m_s"]) < float(
        arms[5]["wrist_velocity_change_max_m_s"]
    )


def test_braking_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    save(arm_score(40, 0.1), "candidate.bvh")
    main(["report", "candidate.bvh", "--braking", "-o", "analysis.json"])
    row = json.loads((tmp_path / "analysis.json").read_text())
    assert row["braking"]["stop_candidate"] is True and row["braking"]["elbow_p95_deg"] > 110
