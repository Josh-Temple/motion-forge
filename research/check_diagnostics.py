"""Verify exported check reports using only the corresponding downloaded clip."""

import json

import numpy as np

from motion_forge.contacts import episodes
from motion_forge.metrics import quality, transition
from motion_forge.rotation import angle, inv, mul


def verify(path, clip, floor):
    result = json.loads(path.read_text("utf-8"))
    edit = clip.meta["history"][-1]
    assert result["version"] == "motion-forge-check/1"
    assert result["edit"] == edit and result["floor_m"] == floor
    expected = quality(clip, floor=floor or 0.0)
    for key in ("support_pairs", "support_markers", "stances", "frames", "fps"):
        assert result[key] == expected[key], key
    assert result["support_samples"] == sum(int(mask.sum()) for mask in clip.contacts.values())
    assert abs(result["duration_s"] - clip.duration) < 1e-10
    expected["velocity_change_max_m_s"] = transition(clip, 0, len(clip))["velocity_change_max_m_s"]
    expected["slide_peak_m_s"] = max(
        (e["slide_peak_m_s"] for e in episodes(clip) or [] if e["pairs"]), default=None
    )
    if floor is None:
        expected["float_max_m"] = expected["penetration_max_m"] = None
    assert len(result["metrics"]) == 10 and len(result["peaks"]) == 8
    for key, value in result["metrics"].items():
        if expected[key] is None:
            assert value is None
        else:
            np.testing.assert_allclose(value, expected[key], atol=1e-9, rtol=1e-10, err_msg=key)

    # Ties have no unique index. Validate the actual joint/time reported in
    # every take, even when the other implementation picked a different tie.
    xyz = clip.fk()[0]
    for key, peak in result["peaks"].items():
        if not peak:
            assert expected[key] is None
            continue
        t, joint = peak["frame"], peak["joint"]
        assert 0 <= t < len(clip)
        assert peak["source_frame"] == (
            edit["stop"] - 1 - t if edit["reverse"] else edit["start"] + t
        )
        j = clip.rig.index(joint)
        point = xyz[:, j]
        if key == "rest_length_error_max_m":
            assert j > 0
            length = np.linalg.norm(point[t] - xyz[t, clip.rig.parents[j]])
            at = abs(length - np.linalg.norm(clip.rig.offsets[j]))
        elif key == "angle_step_max_deg":
            assert t > 0
            at = np.rad2deg(angle(mul(inv(clip.local[t - 1, j]), clip.local[t, j])))
        elif key in {"velocity_change_max_m_s", "root_accel_peak_m_s2"}:
            assert 0 < t < len(clip) - 1
            at = np.linalg.norm(np.diff(point[t - 1 : t + 2], n=2, axis=0)) * clip.fps
            if key == "root_accel_peak_m_s2":
                assert j == 0
                at *= clip.fps
        elif key in {"root_speed_peak_m_s", "slide_peak_m_s"}:
            assert t > 0
            if key == "slide_peak_m_s":
                assert clip.contacts[joint][t - 1 : t + 1].all()
            else:
                assert j == 0
            at = np.linalg.norm(point[t, [0, 2]] - point[t - 1, [0, 2]]) * clip.fps
        elif key == "float_max_m":
            assert clip.contacts[joint][t]
            at = max(0, point[t, 1] - floor)
        elif key == "penetration_max_m":
            assert joint in clip.contacts
            at = max(0, floor - point[t, 1])
        else:
            raise AssertionError(key)
        np.testing.assert_allclose(
            [peak["value"], at], expected[key], atol=1e-9, rtol=1e-10, err_msg=key
        )
    return result
