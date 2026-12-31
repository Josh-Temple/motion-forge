import json
import shutil
import subprocess

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge import load, load_rig
from motion_forge.cli import main


def test_workflow(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    main(["search", "走る"])
    assert json.loads(capsys.readouterr().out)["procedural"][0]["action"] == "run_brake"
    main(["generate", "walk_stop", "-o", "walk.json"])
    main(["inspect", "walk.json", "--rig-only", "-o", "body.rig.json"])
    rig = load_rig("body.rig.json")
    names = rig.names
    mapping = {k: k for k in names if k not in rig.ends}
    (tmp_path / "map.json").write_text(json.dumps(mapping))
    main(["retarget", "walk.json", "body.rig.json", "map.json", "-o", "copy.json"])
    assert_allclose(load("walk.json").fk()[0], load("copy.json").fk()[0], atol=1e-9)
    main(
        [
            "edit",
            "walk.json",
            "--mirror",
            "--speed",
            "1.1",
            "--stride",
            ".96",
            "--ramp-out",
            ".25",
            "--hold",
            ".1",
            "--plant",
            "LeftUpLeg",
            "LeftLeg",
            "LeftFoot",
            "LeftToeBase",
            "--aim",
            "Head",
            "1",
            "1.5",
            "3",
            "--ik",
            "LeftArm",
            "LeftForeArm",
            "LeftHand",
            ".25",
            ".9",
            ".4",
            "-o",
            "edit.json",
        ]
    )
    main(["join", "edit.json", "walk.json", "--overlap", ".25", "-o", "both.json"])
    n = len(load("edit.json"))
    assert len(load("both.json")) == n + 169 - 15
    main(["report", "both.json", "--human", "--seam", str(n - 15), str(n), "-o", "report.json"])
    m = json.loads((tmp_path / "report.json").read_text())
    assert len(m["seams"]) == 2
    assert m["rest_length_error_max_m"] < 1e-8 and m["slide_mean_m_s"] is not None
    main(["convert", "both.json", "--output-scale", ".01", "--output-z-up", "-o", "z.bvh"])
    main(["convert", "z.bvh", "--scale", ".01", "--z-up", "-o", "back.json"])
    assert_allclose(load("back.json").fk()[0], load("both.json").fk()[0], atol=1e-8)
    main(["inspect", "z.bvh"])
    assert json.loads(capsys.readouterr().out)["contacts"] == []


@pytest.mark.skipif(
    any(not shutil.which(k) for k in ("ffmpeg", "ffprobe")), reason="needs ffmpeg tools"
)
def test_video(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(["generate", "tripod", "-o", "insect.json"])
    main(
        [
            "render",
            "insect.json",
            "--view",
            "oblique",
            "--fps",
            "10",
            "--cell",
            "160",
            "120",
            "-o",
            "preview.mp4",
        ]
    )
    data = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", "preview.mp4"]
        )
    )
    assert len(data["streams"]) == 1
    s = data["streams"][0]
    assert (s["codec_name"], s["width"], s["height"], int(s["nb_frames"])) == ("h264", 160, 120, 24)


@pytest.mark.parametrize(
    "args",
    [
        ["generate", "weary", "--speed", "0", "-o", "x.bvh"],
        ["generate", "no-such-clip", "-o", "x.bvh"],
        ["join", "missing", "-o", "result.json"],
        ["edit", "x.xyz", "-o", "x.bvh"],
        ["generate", "quadruped", "--stage", "pin", "-o", "x.bvh"],
    ],
)
def test_bad_command(args, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code != 0
    assert not list(tmp_path.iterdir())


def test_robot_handoff():
    from examples.robot_exchange import transfer
    from motion_forge.metrics import quality

    raw, fixed = transfer()
    assert quality(fixed)["slide_mean_m_s"] < quality(raw)["slide_mean_m_s"] * 0.1
    assert quality(fixed)["penetration_max_m"] < 0.0002
    assert np.array_equal(raw.rig.offsets, fixed.rig.offsets)


def test_tuning_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(["generate", "weary", "--tuning", '{"weary_swing":12}', "-o", "weary.json"])
    assert load("weary.json").meta["tuning"]["weary_swing"] == 12
    with pytest.raises(SystemExit):
        main(["generate", "weary", "--tuning", '{"weary_swing":66}', "-o", "bad.json"])


def test_clip_crop_and_bad_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(["generate", "walk_stop", "-o", "in.json"])
    main(["edit", "in.json", "--crop", "15", "76", "--speed", "2", "-o", "cut.json"])
    src, cut = load("in.json"), load("cut.json")
    assert len(cut) == 31
    assert_allclose(cut.root, src.root[15:76:2])
    (tmp_path / "bad.json").write_text("[]")
    with pytest.raises(SystemExit):
        main(["inspect", "bad.json", "--rig-only"])
    with pytest.raises(SystemExit):
        main(["generate", "jump_land", "--hold", "inf", "-o", "too_long.json"])
