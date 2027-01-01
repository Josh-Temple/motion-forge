import json
from dataclasses import replace

import numpy as np
import pytest

from motion_forge.authoring import generate
from motion_forge.cli import main
from motion_forge.contacts import agreement, episodes
from motion_forge.metrics import infer_contacts, quality
from motion_forge.model import Clip, Rig, save
from research.contact_events import probe
from research.peaks import on_video
from research.viewer import read


def track(bits, fps=20):
    pos = Clip.still(Rig(["tip"], [-1], [[0, 0, 0]]), len(bits), fps)
    pos.contacts["tip"] = np.array([b == "1" for b in bits])
    return pos


def test_support_span_and_returning_path_boundary():
    c = track("11100101")
    c.translations[:, 0, 2] = [0, 0.1, 0, 10, 12, 14, 16, 18]
    c.translations[1, 0, 1] = -0.1
    a, b, last = episodes(c)
    assert a["start"] == 0 and a["stop"] == 3 and a["open_start"] and not a["open_end"]
    assert a["sample_span_s"] == 0.10 and a["pairs"] == 2
    assert a["slide_path_m"] == 0.2 and a["slide_peak_m_s"] == 2
    assert a["displacement_xz_m"] == [0, 0] and a["root_path_m"] == 0.2
    assert a["min_height_frame"] == 1 and a["slide_peak_frame"] == 1
    assert b["slide_path_m"] is None and b["slide_peak_frame"] is None
    assert last["open_end"]
    assert quality(c)["stance_path_max_m"] == a["slide_path_m"]
    assert not episodes(track("00000"))
    assert episodes(replace(c, contacts={})) is None


def test_edges_are_paired_once_by_kind_and_exclude_truncated_boundaries():
    a = track("111000111000111")
    b = track("110001111100001")
    report = agreement(a, b)
    p = report["pooled"]
    assert p["both"] == 6
    assert p["extra"] == 2 and p["missed"] == 3 and p["neither"] == 4
    assert p["precision"] == 6 / 8 and p["recall"] == 6 / 9 and p["iou"] == 6 / 11
    assert p["onset"]["matches"] == p["release"]["matches"] == 2
    assert p["onset"]["mean_abs_s"] == pytest.approx(0.075)
    assert p["onset"]["median_signed_s"] == pytest.approx(0.025)
    strict = agreement(a, b, tolerance=0)["pooled"]
    assert strict["onset"]["matches"] == 0
    assert strict["onset"]["reference_unmatched"] == strict["onset"]["estimate_unmatched"] == 2
    assert strict["onset"]["p95_abs_s"] is None
    empty = track("0000")
    assert agreement(empty, empty)["pooled"]["iou"] is None
    assert agreement(empty, empty)["pooled"]["precision"] is None


def test_reject_incompatible_annotation_axes_and_bad_thresholds():
    c = track("11111")
    for other in (track("00"), track("00000", fps=10), replace(c, contacts={})):
        with pytest.raises(ValueError):
            agreement(c, other)
    with pytest.raises(ValueError):
        agreement(c, c, tolerance=float("inf"))
    for rule in ({"clearance": -1}, {"vertical_speed": np.nan}, {"min_seconds": -0.01}):
        with pytest.raises(ValueError):
            infer_contacts(c, ["tip"], **rule)
    with pytest.raises(ValueError):
        infer_contacts(c, ["tip", "tip"])


def test_roundoff_through_equality_and_horizontal_sliding():
    c = track("11111")
    c.translations[:, 0, 1] = np.array([1, -1, 1, -1, 1]) * 1e-14
    c.translations[:, 0, 0] = np.arange(5)
    est = infer_contacts(c, ["tip"], -0.01, clearance=0.01, vertical_speed=0)
    assert est.contacts["tip"].all()
    assert episodes(est)[0]["slide_peak_m_s"] == 20
    assert not infer_contacts(c, ["tip"], -0.010001, clearance=0.01).contacts["tip"].any()


def test_cli_keeps_planned_and_study_estimates_separate(tmp_path):
    path = tmp_path / "w.json"
    out = tmp_path / "qa.json"
    save(generate("weary"), path)
    opts = ["report", str(path), "--contact-events", "--study", "weary", "-o", str(out)]
    main(opts)
    base = json.loads(out.read_text())
    assert base["mask_agreement"] is None and base["slide_mean_m_s"] < 1e-9
    markers = ["--markers", "LeftToeBase", "RightToeBase"]
    main(opts + markers)
    baseline = json.loads(out.read_text())
    assert baseline["mask_agreement"]["pooled"]["extra"] == 59
    segment = max(baseline["contact_events"], key=lambda s: s["slide_path_m"] or 0)
    assert segment["marker"] == "RightToeBase" and segment["slide_peak_frame"] == 172
    rule = ["--contact-rule", ".035", ".1", ".06"]
    main(opts + markers + rule)
    edited = json.loads(out.read_text())
    assert edited["mask_agreement"]["pooled"]["extra"] == 15
    assert base["study"] == baseline["study"] == edited["study"]
    with pytest.raises(SystemExit):
        main(opts + rule)


def test_reported_events_match_both_metrics_and_media():
    media = {x["action"]: int(x["frames"]) for x in read("video")}
    diagnostic = {
        (r["action"], r["role"]): r
        for r in read("diagnostics")
        if r["role"] in ("reference", "block", "final")
    }
    events = read("peaks")
    assert len(events) == 60
    for r in events:
        if r["event"] == "rotation":
            source = diagnostic[r["action"], r["role"]]
            assert (r["joint"], r["frame"], r["value"]) == tuple(
                source[k] for k in ("peak_body_joint", "peak_body_frame", "peak_body_deg_s")
            )
        if not r["joint"]:
            assert r["event"] == "slide" and r["video_frame"] == ""
            continue
        target = int(r["video_frame"])
        assert 0 <= target < media[r["action"]]
        assert abs(target / 30 - int(r["frame"]) / float(r["fps"])) <= 1 / 30 + 1e-8
    assert on_video(240, 120, 2) == 59 and on_video(1, 60, 2) == 1


def test_factorial_conditions_and_known_floor_failure():
    rows = read("contact_events")
    assert len(rows) == 10 * 2 * 3 * 3 * 4
    assert len(
        {tuple(r[k] for k in ("action", "stage", "fps", "floor_offset_m", "rule")) for r in rows}
    ) == len(rows)
    samples = list(probe(generate("weary"), "weary", "final"))
    assert len(samples) == 12
    assert (
        next(r for r in samples if r["rule"] == "tight" and r["floor_offset_m"] < 0)[
            "estimated_slide_m_s"
        ]
        is None
    )
