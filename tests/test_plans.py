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
