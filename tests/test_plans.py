"""Plans are data and play back deterministically, without external files."""

import json

import numpy as np
import pytest

from motion_forge import load
from motion_forge.authoring import ACTIONS, generate
from motion_forge.cli import main
from motion_forge.composition import compose
from motion_forge.recipe import parse, validate


def test_catalogue_and_instructions():
    for key, (_, label) in ACTIONS.items():
        assert parse(key) == parse(label)
    plan = parse(
        "０．８倍速で歩いて止まる → 0.5秒静止 → 左右反転して気づいて振り向く、速く走って減速する。"
    )
    assert plan["steps"][0]["speed"] == 0.8
    assert plan["steps"][0]["hold_s"] == 0.5
    assert plan["steps"][1]["mirror"]
    assert plan["steps"][2]["speed"] == 1.2
    assert validate(plan) == plan
    assert parse("歩幅1.1倍でゆっくり歩く")["steps"][0]["stride"] == 1.1


@pytest.mark.parametrize(
    "text",
    [
        "",
        "左折して踊る",
        "ゆっくり1.2倍速で走る",
        "振り向く→",
        "3秒静止",
        "歩く→0秒静止",
        "歩く→1秒静止→2秒静止",
        "歩く→0.001秒静止",
        "0倍速で走る",
        "歩幅5倍で歩く",
        "→".join(["振り向く"] * 13),
        "Run_Brake && echo nope",
    ],
)
def test_unknown_or_ambiguous_commands_fail(text):
    with pytest.raises(ValueError):
        parse(text)


@pytest.mark.parametrize(
    "bad",
    [
        {"fps": True},
        {"fps": 12},
        {"overlap_s": 0.001},
        {"version": 2},
        {"steps": []},
        {"steps": [{"action": "walk_stop", "mirror": 1}]},
        {"steps": [{"action": "walk_stop", "speed": float("nan")}]},
        {"steps": [{"action": "walk_stop", "stride": False}]},
        {"steps": [{"action": "walk_stop", "hold_s": float("inf")}]},
        {"steps": [{"action": "walk_stop", "tuning": {"run_lift": 0.4}}]},
        {"steps": [{"action": "run_brake", "tuning": {"run_elbow_lag": 0.1}}]},
        {"steps": [{"action": "pickup", "file": "assets/carry.bvh"}]},
        {"path": "/tmp"},
    ],
)
def test_invalid_plans_fail_closed(bad):
    with pytest.raises(ValueError):
        validate({**parse("歩く"), **bad})


def test_authored_input_and_rotated_forward_path():
    original = generate("notice_turn")
    single, report = compose(parse("振り向く"))
    np.testing.assert_allclose(single.fk()[0], original.fk()[0], atol=1e-10)
    assert not report["decisions"]
    for sign, word in ((1, ""), (-1, "左右反転して")):
        c, a = compose(parse(word + "振り向く→歩いて止まる", overlap_s=0.3))
        d = a["decisions"][0]
        assert len(d["trials"]) == 1 and not d["changed"]
        assert sign * d["yaw_rad"] > 1.50
        assert c.root[-1, 0] * sign > 1.75
        assert abs(c.root[-1, 2]) < 0.35


def test_stills_and_multiple_boundaries():
    plan = parse("歩く→0.5秒静止→振り向く→0.25秒静止→歩いて止まる→1秒静止", fps=24)
    before = json.dumps(plan)
    c, a = compose(plan)
    assert before == json.dumps(plan)
    assert len(a["decisions"]) == 2
    assert [s["seconds"] for s in a["stills"]] == [0.5, 0.25, 1]
    for s in a["stills"]:
        first, last = s["start"], s["stop"]
        assert (last - first - 1) / c.fps == s["seconds"]
        p = c.fk()[0]
        assert np.max(np.abs(p[first:last] - p[first])) < 1e-9
    assert len(c.sources) == 3
    assert c.meta["sequence"]["plan"] == plan
    assert a["quality"]["rest_length_error_max_m"] < 1e-10
    with pytest.raises(ValueError, match="両足"):
        compose(parse("持ち運ぶ→1秒静止"))
    with pytest.raises(ValueError, match="overlap"):
        compose(parse("振り向く→歩く", overlap_s=0.9))


def test_cli_plan_and_direct_output(tmp_path):
    plan, clip, audit = (tmp_path / n for n in ("plan.json", "clip.json", "audit.json"))
    text = "走って減速→跳んで着地"
    main(["plan", text, "-o", str(plan)])
    main(["compose", "--plan", str(plan), "-o", str(clip), "--audit", str(audit)])
    report = json.loads(audit.read_text("utf-8"))
    assert report["plan"] == json.loads(plan.read_text("utf-8"))
    assert load(clip).meta["sequence"]["warnings"] == report["warnings"]
    export = tmp_path / "out.bvh"
    main(["compose", "--text", text, "-o", str(export), "--audit", str(audit)])
    np.testing.assert_allclose(load(clip).fk()[0], load(export).fk()[0], rtol=0, atol=1e-8)
    for out, report in ((clip, clip), (plan, audit), (clip, plan)):
        before = plan.read_bytes()
        with pytest.raises(SystemExit):
            main(["compose", "--plan", str(plan), "-o", str(out), "--audit", str(report)])
        assert plan.read_bytes() == before


def test_conditional_export_preserves_previous_motion(tmp_path):
    source = tmp_path / "existing.json"
    source.write_text("keep me")
    audit = tmp_path / "report.json"
    with pytest.raises(SystemExit):
        main(
            [
                "compose",
                "--text",
                "拾う→運ぶ",
                "--require-clean",
                "--audit",
                str(audit),
                "-o",
                str(source),
            ]
        )
    assert "no_prop_constraint_across_actions" in json.loads(audit.read_text())["warnings"]
    assert source.read_text() == "keep me"


def test_velocity_join_endpoints_and_rig_offsets():
    from motion_forge.timeline import join

    a, b = generate("walk_stop"), generate("run_brake")
    c = join(a, b, 0.5, travel="velocity")
    start = len(a) - 30
    np.testing.assert_allclose(c.root[: start + 2, [0, 2]], a.root[: start + 2, [0, 2]], atol=1e-12)
    np.testing.assert_allclose(
        np.diff(c.root[len(a) - 2 :, [0, 2]], axis=0),
        np.diff(b.root[28:, [0, 2]], axis=0),
        atol=1e-12,
    )
    default = join(a, b, 0.5)
    np.testing.assert_allclose(c.root[:, 1], default.root[:, 1])
    np.testing.assert_allclose(c.local, default.local)
    for key, mask in c.contacts.items():
        np.testing.assert_array_equal(mask, default.contacts[key])
    for opts in [{"seconds": 2 / 60, "travel": "velocity"}, {"travel": "magic"}]:
        with pytest.raises(ValueError):
            join(a, b, **opts)


def test_example_reduces_the_velocity_spike_and_keeps_the_hold():
    from pathlib import Path

    from jsonschema import validate as schema_validate

    from research.showcase import PLAN, versions

    plan = json.loads(PLAN.read_text("utf-8"))
    schema_validate(plan, json.loads(Path("docs/plan.schema.json").read_text("utf-8")))
    base, result, initial, final = versions()
    assert (len(base), len(result)) == (442, 424)
    assert final["stills"] == initial["stills"] and not final["warnings"]
    assert "join 2: short_swing" in initial["warnings"]
    assert final["joins"][1]["travel"] == "velocity"
    assert final["joins"][1]["heel_level"]["peak_deg"] < 0.18
    assert final["decisions"][1]["final"]["velocity_change_max_m_s"] < 2.26
    assert initial["decisions"][1]["final"]["velocity_change_max_m_s"] > 5.85
    assert final["quality"]["float_max_m"] < 0.0001
    assert max(initial["sole_penetration_max_m"], final["sole_penetration_max_m"]) < 1.0e-8
    np.testing.assert_allclose(
        load("assets/turn_run.bvh").fk()[0], result.fk()[0], atol=1e-8, rtol=0
    )


def test_rejected_one_frame_gap_and_accepted_alternatives():
    c, audit = compose(parse("疲れた歩行 → 走って減速"))
    d = audit["decisions"][0]
    one = next(r for r in d["trials"] if r["overlap_frames"] == 30 and r["travel"] == "position")
    assert "short_swing" in one["rejected"]
    assert any(e["stop"] - e["start"] == 1 for e in one["short_swings"])
    assert one["metrics"]["local"]["velocity_change_max_m_s"] > 11
    assert not d["trials"][d["selected"]]["rejected"]
    assert d["final"]["velocity_change_max_m_s"] < 1.22
    assert not audit["warnings"]
    assert c.meta["sequence"]["joins"] == audit["joins"]


def test_final_90_pair_screen_and_old_baselines():
    from research.viewer import read

    initial = read("sequence_pairs_initial")
    speed = read("sequence_pairs_velocity")
    final = read("sequence_pairs")
    assert (len(initial), len(speed), len(final)) == (450, 900, 1586)

    def selected(rows):
        return {(r["left"], r["right"]): r for r in rows if r["chosen"] == "True"}

    assert len(selected(initial)) == len(selected(speed)) == len(selected(final)) == 90
    choices = list(selected(final).values())
    assert sum(r["travel"] == "velocity" for r in choices) == 42
    assert sum(float(r["leveled_deg"]) > 0 for r in choices) == 13
    assert sum(bool(r["warnings"]) for r in choices) == 12
    assert sum(float(r["float_m"]) > 1e-4 for r in choices) == 2
    assert max(float(r["slide_m_s"]) for r in choices) < 1e-6
    assert max(float(r["floor_m"]) for r in choices) < 1e-6
    for r in choices:
        assert not r["rejected"] and int(r["short_swings"]) == 0
        if r["selected"] != "0":
            assert float(r["peak_m_s"]) <= 0.99 * float(r["baseline_m_s"])
    for a, b in zip(
        (r for r in initial if r["trial"] == "0"),
        (r for r in final if r["trial"] == "0"),
        strict=True,
    ):
        assert (a["left"], a["right"]) == (b["left"], b["right"])
        assert float(a["peak_m_s"]) == pytest.approx(float(b["peak_m_s"]), abs=1e-8)


def test_sampling_rates_compare_the_same_authored_pairs(tmp_path):
    from pathlib import Path

    from research.sequence_summary import PAIRS, describe, read_trials
    from research.viewer import read

    trials = Path("reports/sequence_pairs.csv")
    ref = read_trials(trials)
    summary = read("sequence_fps")
    assert [r for r in summary if r["fps"] == "60"] == [
        {k: str(v) for k, v in row.items()} for row in ref
    ]
    assert describe(ref, ref)["other_overlap_or_method"] == 0
    for fps, total, warn, floating in ((30, 1546, 16, 2), (60, 1586, 12, 2), (120, 1614, 13, 3)):
        rows = [r for r in summary if int(r["fps"]) == fps]
        assert tuple((r["left"], r["right"]) for r in rows) == PAIRS
        assert sum(int(r["trials"]) for r in rows) == total
        assert sum(bool(r["final_warnings"]) for r in rows) == warn
        assert sum(float(r["final_float_m"]) > 1e-4 for r in rows) == floating
        assert all(float(r["final_peak_m_s"]) <= float(r["initial_peak_m_s"]) for r in rows)
    incomplete = tmp_path / "incomplete.csv"
    incomplete.write_text("\n".join(trials.read_text("utf-8").splitlines()[:3]), "utf-8")
    with pytest.raises(ValueError, match="incomplete trial data"):
        read_trials(incomplete)


def test_mild_heel_error_after_retiming_is_checked_before_any_join():
    from motion_forge.composition import _author

    plan = parse("ゆっくり振り向く", fps=24)
    initial = _author(plan["steps"][0], 24)
    final, audit = compose(plan)
    (check,) = audit["edited_supports"]
    assert check["accepted"] and check["step"] == 1
    assert check["initial_float_m"] > 1e-4 and audit["quality"]["float_max_m"] < 1e-5
    assert check["max_edit_m"] < 0.001
    assert not audit["warnings"] and not audit["decisions"]
    for key in initial.contacts:
        np.testing.assert_array_equal(initial.contacts[key], final.contacts[key])


def test_warnings_cover_entire_motion_and_preserve_audited_limits(tmp_path):
    from motion_forge.composition import _assemble, _check_edited_feet

    plan = parse("歩く")
    step = generate("walk_stop")
    step.translations[:, 0, 1] += 0.02
    out, check = _check_edited_feet(step)
    assert out is step and check["rejected"]
    _, result = _assemble(plan, [step])
    assert "support_float" in result["warnings"]
    _, gaps = compose(parse("2倍つまずく"))
    assert "short_swing" in gaps["warnings"] and gaps["short_swings"]
    for bad in (0, -1, 181, True, "20", float("nan")):
        with pytest.raises(ValueError, match="max_step_deg"):
            compose(plan, max_step_deg=bad)
    output = tmp_path / "output.json"
    source = tmp_path / "fast.json"
    report = tmp_path / "details.json"
    source.write_text(json.dumps(parse("2倍走る", fps=30)), "utf-8")
    with pytest.raises(SystemExit):
        main(
            [
                "compose",
                "--plan",
                str(source),
                "--max-step-deg",
                "30",
                "--require-clean",
                "--audit",
                str(report),
                "-o",
                str(output),
            ]
        )
    assert not output.exists()
    audit = json.loads(report.read_text("utf-8"))
    assert audit["max_step_deg"] == 30 and audit["quality"]["angle_step_max_deg"] > 44
    assert "angle_step_max_deg" in audit["warnings"]
    clip, good = compose(parse("2倍走る", fps=60), max_step_deg=30)
    assert "angle_step_max_deg" not in good["warnings"]
    assert clip.meta["sequence"]["max_step_deg"] == 30


def test_six_rate_edit_screen_tracks_the_full_sampled_motion():
    from research.sampling import RATES, SETTINGS
    from research.viewer import read

    rows = read("sampling")
    assert len(rows) == len(RATES) * len(ACTIONS) * len(SETTINGS) == 660
    assert len({(r["fps"], r["action"], r["speed"], r["stride"]) for r in rows}) == len(rows)
    corrected = [r for r in rows if r["heel"]]
    assert len(corrected) == 12
    assert {r["action"] for r in corrected} == {"notice_turn"}
    assert {int(r["fps"]) for r in corrected} == {24, 25}
    assert all(r["heel"] == "accepted" and float(r["before_float_mm"]) > 0.1 for r in corrected)
    assert max(float(r["final_float_mm"]) for r in corrected) < 0.0022
    assert max(float(r["final_float_mm"]) for r in rows) <= 0.1
    assert max(float(r["max_move_mm"]) for r in rows) < 0.166
    assert sum("angle_step_max_deg" in r["warnings"] for r in rows) == 22
    assert sum("short_swing" in r["warnings"] for r in rows) == 5
    assert all(float(r["floor_mm"]) < 1e-5 and float(r["slide_mm_s"]) < 1e-5 for r in rows)
