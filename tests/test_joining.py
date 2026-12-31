import json
from dataclasses import replace

import pytest

from motion_forge import load, save
from motion_forge.authoring import SUPPORTS, generate
from motion_forge.cli import main
from motion_forge.joining import checked_match
from motion_forge.metrics import transition
from research.checked import ADDITIONAL, PAIRS, RETEST
from research.viewer import read


def test_pose_only_ranking_can_worsen_after_stabilization():
    a, b = generate("pickup"), generate("carry")
    before = a.to_dict(), b.to_dict()
    record = checked_match(a, b, 0.5, head=0.8, supports=SUPPORTS)
    assert (a.to_dict(), b.to_dict()) == before
    assert record["proposal"]["head_frames"] == 22 and record["head_frames"] == 0
    assert record["status"] == "keep_full"
    assert "insufficient_velocity_improvement" in record["rejected"]
    assert record["baseline"]["local"]["velocity_change_max_m_s"] < 0.62
    assert record["candidate"]["local"]["velocity_change_max_m_s"] > 1.35


def test_reject_relative_improvement_with_a_large_spike():
    a, b = generate("notice_turn"), generate("sidestep")
    r = checked_match(a, b, 2 / 60, head=0.8, supports=SUPPORTS)
    assert r["status"] == "keep_full" and r["head_frames"] == 0
    assert (
        r["candidate"]["local"]["velocity_change_max_m_s"]
        < r["baseline"]["local"]["velocity_change_max_m_s"]
    )
    for reason in ("short_overlap", "source_limit.velocity_change_max_m_s"):
        assert reason in r["rejected"] and reason in r["baseline_warnings"]
    r = checked_match(a, b, 2 / 60)
    assert r["status"] == "no_trim" and r["candidate"] is None
    assert "short_overlap" in r["baseline_warnings"]


def test_unknown_contact_evidence_and_bounds():
    a, b = generate("stumble"), generate("weary")
    b = replace(b, contacts={})
    r = checked_match(a, b, 0.5, head=0.8)
    assert r["status"] == "keep_full"
    assert "different_contact_markers" in r["rejected"]
    assert "insufficient_support" in r["rejected"]
    for opts in ({"supports": SUPPORTS}, {"yaw": float("nan")}, {"floor": float("inf")}):
        with pytest.raises(ValueError):
            checked_match(a, b, **opts)


def test_explicit_join_reproduces_the_suggestion(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    a, b = generate("stumble"), generate("weary")
    save(a, "a.json")
    save(b, "b.json")
    args = ["a.json", "b.json", "--overlap", ".5", "--mannequin"]
    with pytest.raises(SystemExit):
        main(["match", *args, "--max-head", ".8"])
    main(["match", *args, "--checked", "--max-head", ".8", "-o", "choice.json"])
    r = json.loads((tmp_path / "choice.json").read_text())
    assert r["status"] == "suggest_trim" and r["head_frames"] == 42
    assert r["tail_frames"] == 0 and not r["rejected"]
    main(["join", *args, "--skip-head", str(r["head_frames"]), "-o", "result.json"])
    c = load("result.json")
    assert len(c) == len(a) + len(b) - 30 - 42
    target = r["candidate"]["local"]
    checked = transition(c, target["start"], target["stop"])
    for key in (
        "slide_mean_m_s",
        "angle_step_max_deg",
        "velocity_change_max_m_s",
        "root_accel_peak_m_s2",
    ):
        assert checked[key] == pytest.approx(target[key], abs=1e-8)
    assert checked["velocity_change_max_m_s"] < 1.9


def test_fixed_experiment_and_recheck_agree_on_numerical_outcomes():
    original = read("checked_initial")
    checked = read("checked")
    assert len(original) == 50 and len(checked) == 75
    assert len(set(PAIRS + ADDITIONAL + RETEST)) == 15
    baseline = {
        (x["first_action"], x["second_action"], x["overlap"]): x
        for x in read("transitions")
        if x["method"] == "stabilize"
    }
    for i, row in enumerate(checked):
        if i < len(original):
            for k, v in original[i].items():
                if k not in ("selected_frames", "status", "rejected"):
                    assert row[k] == v
        if row["group"] == "initial":
            key = row["first"], row["second"], row["overlap"]
            assert (
                row["baseline_local_velocity_change_max_m_s"]
                == baseline[key]["velocity_change_max_m_s"]
            )
        if row["status"] == "suggest_trim":
            assert int(row["overlap"]) >= 3
            assert int(row["selected_frames"]) > 0 and not row["rejected"]
            assert float(row["candidate_local_velocity_change_max_m_s"]) <= 0.99 * float(
                row["baseline_local_velocity_change_max_m_s"]
            )
            for k in ["angle_step_max_deg", "root_accel_peak_m_s2", "velocity_change_max_m_s"]:
                assert float(row["candidate_local_" + k]) <= 1.25 * float(row["source_" + k]) + 2e-7
        else:
            assert int(row["selected_frames"]) == 0
