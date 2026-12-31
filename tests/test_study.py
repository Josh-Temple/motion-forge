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
