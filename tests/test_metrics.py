import numpy as np
import pytest

from motion_forge import Clip, Rig
from motion_forge.catalog import search
from motion_forge.metrics import flexion, infer_contacts, quality, seam


def test_slide_cannot_hide_behind_horizontal_speed():
    c = Clip.still(Rig(["root", "leg"], [-1, 0], [[0, 1, 0], [0, -1, 0]]), 31)
    c.translations[:, 0, 0] = np.linspace(0, 3, 31)
    assert quality(c)["slide_mean_m_s"] is None
    c = infer_contacts(c, ["leg"])
    metrics = quality(c)
    assert metrics["slide_mean_m_s"] == pytest.approx(3)
    assert metrics["stance_path_max_m"] == pytest.approx(3)
    assert metrics["support_pairs"] == 30
    assert seam(c, 3)["max_velocity_change_m_s"] < 1e-10
    c.translations[5, 1, 1] = -0.12
    c.translations[6, 1, 1] = 0.08
    m = quality(c)
    assert m["rest_length_error_max_m"] == pytest.approx(0.12)
    assert m["float_max_m"] == pytest.approx(0.08)
    assert m["penetration_max_m"] == pytest.approx(0.12)
    assert seam(c, 5)["max_velocity_change_m_s"] > 3


def test_mask_gaps_and_singletons():
    c = Clip.still(Rig(["root"], [-1], [[0, 0, 0]]), 5)
    c.contacts = {"root": np.array([True, True, False, True, True])}
    c.translations[2, 0, 0] = 100
    assert quality(c)["slide_mean_m_s"] == 0
    assert quality(c.crop(0, 1))["angle_step_max_deg"] is None
    assert quality(c.crop(0, 1))["slide_mean_m_s"] is None
    c.local[1] *= -1
    assert quality(c)["angular_peak_deg_s"] == 0
    assert quality(c)["rest_length_error_max_m"] is None


def test_flexion():
    pos = np.array([[[0, 1, 0], [0, 0, 0], [0, 0, 1]]])
    assert flexion(pos, 0, 1, 2)[0] == pytest.approx(90)
    with pytest.raises(ValueError):
        flexion(pos, 0, 1, 1)


def test_unique_study():
    rows = search()
    assert len(rows) == len({r["sha256"] for r in rows}) >= 50
    assert len(search("reference")) == len({r["action"] for r in search("reference")}) == 10
    assert search("転回 69_59")[0]["action"] == "sidestep"
    for r in rows:
        assert 0 < int(r["first"]) < int(r["last"])
