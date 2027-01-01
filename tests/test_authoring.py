import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge.authoring import ACTIONS, generate
from motion_forge.catalog import search
from motion_forge.metrics import human_features, quality
from motion_forge.render import timed_board


@pytest.mark.parametrize("action", list(ACTIONS))
def test_scores_against_geometric_contract(action):
    row = search(action + " reference")[0]
    c = generate(action)
    assert c.duration == pytest.approx((int(row["last"]) - int(row["first"])) / 120)
    assert all(s["kind"] == "procedural" for s in c.sources)
    assert len(c.contacts) == 2
    m = quality(c)
    assert m["support_pairs"] > 30
    assert m["rest_length_error_max_m"] < 1e-10
    assert m["slide_mean_m_s"] < 1e-7
    assert m["float_max_m"] < 1e-7
    assert m["root_accel_peak_m_s2"] < 30
    assert m["angle_step_max_deg"] < 15
    p = c.fk()[0]
    feet = [
        c.rig.index(s + k) for s in ("Left", "Right") for k in ("ToeBase", "Heel", "ToeBase__end")
    ]
    assert p[:, feet, 1].min() > -1e-7
    assert human_features(c)["knee_max_deg"] < 145
    block = generate(action, stage="block")
    assert quality(block)["slide_mean_m_s"] > m["slide_mean_m_s"]
    assert not np.allclose(c.local, generate(action, stage="pin").local)
    assert_allclose(c.root, generate(action).root)


def test_features_separate_intents():
    for action in ("walk_stop", "run_brake"):
        m = quality(generate(action))
        assert m["root_end_m_s"] < 0.16 < m["root_start_m_s"]
    assert quality(generate("run_brake"))["root_start_m_s"] > 2
    jump = generate("jump_land")
    m = human_features(jump)
    assert 0.4 < m["unsupported_longest_s"] < 0.5
    assert m["pre_dip_m"] > 0.15 and m["post_contact_drop_m"] > 0.12
    air = ~np.any(list(jump.contacts.values()), axis=0)
    assert_allclose(np.diff(jump.root[air, 1], n=2) * jump.fps**2, -9.81, atol=1e-7)
    assert human_features(generate("carry"))["hand_gap_sd_m"] < 0.005
    assert human_features(generate("pickup"))["wrist_min_m"] < 0.31
    assert human_features(generate("notice_turn"))["head_yaw_span_deg"] > 90


def test_render_camera_time_and_bounds():
    a, b = generate("walk_stop", fps=30), generate("walk_stop", fps=60)
    board = timed_board([a, b], human=True)
    assert board.frames == 84
    assert board.frame(16).size == (800, 900)
    for row in board.coords:
        for points in row:
            assert np.all(points[:, :, :2] > 0)
            assert np.all(points[:, :, :2] < board.cell)
    with pytest.raises(ValueError):
        timed_board([a, b.crop(0, 12)])


def test_bad_action_or_fps():
    with pytest.raises(ValueError):
        generate("fly")
    with pytest.raises(ValueError):
        generate("carry", fps=0)


def test_contact_unknown_and_render_timebase():
    c = generate("jump_land")
    c.contacts = {}
    assert human_features(c)["unsupported_longest_s"] is None
    board = timed_board([c], fps=24)
    assert board.fps == 24
    assert board.frames == 72


def test_seated_hand_tips_clear_thigh_axes():
    from motion_forge.metrics import point_segment_distance

    c = generate("sit_rise")
    p = c.fk()[0]
    for side in ("Left", "Right"):
        tip, hip, knee = (p[:, c.rig.index(side + k)] for k in ("Hand__end", "UpLeg", "Leg"))
        assert point_segment_distance(tip, hip, knee).min() > 0.06


def test_tuning_replay_and_scope():
    from motion_forge.authoring import Tuning
    from research.calibration import PREVIOUS

    for name in ("walk_stop", "weary", "jump_land", "run_brake", "notice_turn", "stumble"):
        current = generate(name)
        before = generate(name, tuning=PREVIOUS)
        replay = generate(name, tuning=Tuning(**current.meta["tuning"]))
        assert_allclose(current.fk()[0], replay.fk()[0])
        assert not np.allclose(current.local, before.local)
        for marker in current.contacts:
            assert np.array_equal(current.contacts[marker], before.contacts[marker])
    with pytest.raises(ValueError):
        generate("weary", stage="block", tuning=PREVIOUS)
    with pytest.raises(ValueError):
        Tuning(landing_depth=0.0)


def test_changed_turn_still_leads_from_head():
    from motion_forge.rotation import rotate

    c = generate("notice_turn")
    q = c.fk()[1]

    def crossing(joint):
        forward = rotate(q[:, c.rig.index(joint)], [0, 0, 1])
        return np.flatnonzero(np.rad2deg(np.arctan2(forward[:, 0], forward[:, 2])) > 10)[0]

    assert crossing("Head") < crossing("Chest") < crossing("Hips")
