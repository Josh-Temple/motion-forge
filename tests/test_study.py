"""Offline consistency of the public manifests, clips and portable viewer inputs."""

import json
from pathlib import Path

import numpy as np

from motion_forge import load
from motion_forge.authoring import ACTIONS, generate
from motion_forge.catalog import search
from research.viewer import build, read


def test_study_manifest_is_complete():
    entries = search()
    main = [r for r in entries if r["role"] != "context"]
    assert len(main) >= 50
    assert len({r["take"] for r in entries}) == len(entries)
    measured = {r["take"]: r for r in read("measured")}
    assert set(measured) == {r["take"] for r in entries}
    for entry in entries:
        row = measured[entry["take"]]
        assert all(row[k] == v for k, v in entry.items())
        assert int(row["frames"]) == int(entry["last"]) - int(entry["first"]) + 1
    for name in ACTIONS:
        assert sum(r["action"] == name for r in main) >= 2


def test_packaged_video_and_motion_match_reports():
    media = {r["action"]: r for r in read("video")}
    script = Path("viewer/data.js").read_text(encoding="utf-8")
    studies = json.loads(script.removeprefix("const studies=").removesuffix(";\n"))
    assert studies == build()
    assert list(ACTIONS) == [s["id"] for s in studies]
    for study in studies:
        name = study["id"]
        row = media[name]
        assert int(row["frames"]) == round(study["seconds"] * 30)
        assert row["take"] == study["take"]
        assert int(row["bytes"]) == Path(f"viewer/media/{name}.mp4").stat().st_size
        motion = load(f"assets/{name}.bvh")
        original = generate(name)
        ids = [motion.rig.index(k) for k in original.rig.names]
        np.testing.assert_allclose(original.fk()[0], motion.fk()[0][:, ids], rtol=0, atol=1e-8)


def test_contact_sensitivity_and_joint_peaks_are_traceable():
    measured = {(r["action"], r["take"], r["role"]): r for r in read("measured")}
    authored = {(r["action"], "", r["stage"]): r for r in read("authored") if r["stage"] != "pin"}
    inputs = {**measured, **authored}
    checks = read("diagnostics")
    assert len(checks) == len(inputs)
    for row in checks:
        source = inputs.pop((row["action"], row["take"], row["role"]))
        assert row["peak_body_deg_s"] == source["body_world_peak_deg_s"]
        assert row["slide_35_m_s"] == source.get("inferred_slide_m_s", source["slide_mean_m_s"])
        assert 0 < int(row["peak_body_frame"]) < int(source["frames"])
        assert bool(row["extra_35"]) == (row["role"] in ("block", "final"))
    assert not inputs


def test_comparisons_have_common_masks_and_no_context_cases():
    from motion_forge.metrics import human_features, infer_contacts
    from research.corpus import MARKERS
    from research.profiles import comparisons

    expected = list(comparisons())
    actual = read("profiles")
    assert {r["action"] for r in actual} == set(ACTIONS)
    for a, b in zip(actual, expected, strict=True):
        assert (
            a["feature"] == b["feature"] and a["action"] == b["action"] and a["take"] == b["take"]
        )
        assert int(a["group_n"]) == sum(
            s["role"] != "context" and s["action"] == a["action"] for s in search()
        )
        for key in ("minimum", "median", "maximum", "reference", "block", "final"):
            np.testing.assert_allclose(float(a[key]), b[key], rtol=0, atol=1e-8)
    drop = next(r for r in actual if r["feature"] == "post_contact_drop_m")
    c = generate("jump_land")
    inferred = human_features(infer_contacts(c, MARKERS))["post_contact_drop_m"]
    assert abs(float(drop["final"]) - inferred) < 1e-8
    assert abs(float(drop["final"]) - human_features(c)["post_contact_drop_m"]) > 0.04


def test_installed_ranges_are_generated_from_same_examples():
    from motion_forge.study import ranges
    from research.profiles import comparisons
    from research.profiles import ranges as extract

    expected = extract(list(comparisons()))
    assert ranges() == expected
    assert len(search("走る")) == 7
    assert search("拾う 115_08 reference") == search("115_08")


def test_offline_comparison_matches_all_twenty_published_tracks():
    from motion_forge.study import compare

    for action in ACTIONS:
        expected = [x for x in read("profiles") if x["action"] == action]
        for stage, column in (("block", "block"), ("final", "final")):
            c = generate(action, stage=stage)
            source = c.to_dict()
            result = compare(c, action)
            assert len(result["takes"]) == int(expected[0]["group_n"])
            assert result["reestimated_contacts"]["clearance_m"] == 0.035
            for row in expected:
                item = result["features"][row["feature"]]
                np.testing.assert_allclose(item["value"], float(row[column]), rtol=0, atol=1.1e-8)
                assert item["relation"] in {"above", "below", "within"}
            assert source == c.to_dict()


def test_absent_or_unusable_measurements_do_not_pass():
    from motion_forge.rigging import place
    from motion_forge.study import compare

    rotated = place(generate("sidestep"), np.pi / 2)
    result = compare(rotated, "sidestep")
    assert "align_initial_forward_to_positive_z" in result["warnings"]
    assert result["features"]["root_x_range_m"]["relation"] == "unavailable"
    jump = generate("jump_land")
    jump.translations[:, 0, 1] += 10
    result = compare(jump, "jump_land")
    assert "no_inferred_support_pairs" in result["warnings"]
    for key in ("pre_dip_m", "post_contact_drop_m", "slide_35_m_s", "unsupported_longest_s"):
        assert result["features"][key]["relation"] == "unavailable"
    aligned = compare(jump, "jump_land", floor=10)
    assert aligned["features"]["post_contact_drop_m"]["relation"] == "within"


def test_compare_cli_respects_missing_annotations_and_installed_names(tmp_path):
    import pytest

    from motion_forge.cli import main

    out = tmp_path / "result.json"
    main(["report", "assets/jump_land.bvh", "--study", "jump_land", "-o", str(out)])
    data = json.loads(out.read_text())
    assert data["slide_mean_m_s"] is None
    assert data["study"]["features"]["slide_35_m_s"]["value"] is not None
    assert data["study"]["warnings"] == ["sample_rate_differs_from_study"]
    main(["generate", "quadruped", "-o", str(tmp_path / "q.json")])
    with pytest.raises(SystemExit):
        main(["report", str(tmp_path / "q.json"), "--study", "walk_stop"])
