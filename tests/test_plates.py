"""Synthetic timing checks. No experimental files or network are needed."""

import csv
from pathlib import Path

import numpy as np
import pytest

from motion_forge.metrics import point_support
from research.plates import Walk, aggregate, heel_trough, parse, plate_windows, score, source


def test_point_support_keeps_units_types_and_rejects_missing_values():
    assert point_support([1, 1, 1], 30, 1).all()
    assert not point_support([0.1], 30).any()
    assert point_support([0.1], 30, 0.1, min_seconds=0).all()
    assert point_support([0, 1, 2], 10, 0, vertical_speed=100).tolist() == [True, False, False]
    for a, fps in (([], 30), ([None], 30), ([0, np.nan], 30), ([[0]], 1), ([0], 0), ([0], True)):
        with pytest.raises(ValueError):
            point_support(a, fps)


def synthetic():
    # Two stationary pairs of landmarks one metre apart. Force 1 targets L, 2 targets R.
    feet = np.zeros((240, 2, 2, 3))
    feet[:, 1, :, 0] = 1
    feet[:, :, 0, 2] = -0.1
    feet[:, :, 1, 2] = 0.1
    force = np.zeros((720, 2))
    cop = np.zeros((720, 2, 2))
    force[120:400, 0] = 30
    force[310:600, 1] = 100
    cop[:, 0, 0] = 1
    return Walk(feet, force, cop)


def test_assignment_depends_on_pressure_position_and_filters_partial_loads():
    walk = synthetic()
    a, b = plate_windows(walk)
    assert a["side"] == "L" and b["side"] == "R"
    assert a["status"] == b["status"] == "ok" and a["share"] == 1
    assert [x["plate"] for x in plate_windows(walk, 40)] == [2]
    walk.fy[600:, 1] = 90
    walk.fy[:4, 0] = 30
    assert [x["status"] for x in plate_windows(walk)] == ["ok", "edge"]
    walk.cop[:, 0, 0] = 0.5
    assert plate_windows(walk)[0]["status"] == "ambiguous"


def test_split_load_on_two_plates_is_not_counted_twice():
    walk = synthetic()
    walk.cop[:, 0, 0] = 0
    assert all(w["status"] == "split" for w in plate_windows(walk))


def test_edges_are_scored_at_original_rate_and_nonmatches_remain_missing():
    mask = np.zeros(170, dtype=bool)
    mask[50:90] = True
    measured = score(mask, 148, 271)
    assert measured["onset_ms"] == pytest.approx(2000 / 450)
    assert measured["release_ms"] == pytest.approx(-1000 / 450)
    blank = score(np.zeros_like(mask), 148, 271)
    assert blank["onset_ms"] is None
    assert aggregate([blank])["precision"] is None
    all_trials = aggregate([measured, blank])
    assert all_trials["onset_missing"] == 1
    assert all_trials["onset_mae_ms"] == measured["onset_ms"]
    mask[40:42] = True
    assert score(mask, 148, 271)["onset_extra"] == 1


def test_heel_trough_requires_a_recent_drop_and_rebound():
    mask = np.zeros(90, dtype=bool)
    mask[30:50] = True
    h = np.zeros(90)
    np.testing.assert_array_equal(heel_trough(mask, h, 150), mask)
    h[23] = -0.005
    rolled = heel_trough(mask, h, 150)
    assert np.flatnonzero(rolled).tolist() == list(range(23, 50))
    assert not mask[25]
    h[23] = 0
    h[3] = -0.005
    np.testing.assert_array_equal(heel_trough(mask, h, 150), mask)
    h[23] = -0.005
    h[26] = -0.0049
    np.testing.assert_array_equal(heel_trough(mask, h, 150), mask)


def test_cache_is_pinned_and_never_auto_downloads_or_overwrites(tmp_path):
    with pytest.raises(FileNotFoundError):
        source(tmp_path, "walk1.trc", False)
    path = tmp_path / "walk1.trc"
    path.write_text("unrelated input")
    with pytest.raises(ValueError, match="unexpected input"):
        source(tmp_path, "walk1.trc", True)
    assert path.read_text() == "unrelated input"


def tables():
    names = [side + "." + joint for side in ("R", "L") for joint in ("Heel", "MT1", "MT5")]
    names.extend("P" + str(k) for k in range(22))
    labels = ["Frame#", "Time"]
    for name in names:
        labels.extend([name, "", ""])
    labels.extend(["V_extra", "", ""])
    trc = [
        "",
        "",
        "150 150 1 28 mm",
        "\t".join(labels),
        "",
        "",
        "\t".join(["1", "0"] + ["125"] * 84 + [""] * 3),
    ]
    keys = [f"{key}{k}" for k in range(1, 8) for key in ("FX", "FY", "FZ", "X", "Y", "Z", "MZ")]
    force = [
        "[Force Data]",
        "NumberOfForcePlates=7",
        "SampleRate=450.000000",
        "NumberOfSamples=3",
        " ".join(["#Sample", *keys]),
    ]
    force.extend([" ".join([str(i)] + ["200"] * 49) for i in range(1, 4)])
    return trc, force


def test_read_cortex_marker_and_cop_units_time_origin_and_empty_extras():
    markers, force = tables()
    result = parse(markers, force)
    assert result.feet.shape == (1, 2, 2, 3)
    assert (result.feet == 0.125).all()
    assert (result.fy == 200).all()
    assert (result.cop == 0.2).all()
    with pytest.raises(ValueError, match="TRC columns"):
        parse([*markers[:-1], markers[-1] + "1"], force)
    with pytest.raises(ValueError, match="time origin"):
        parse([*markers[:-1], markers[-1].replace("1\t0\t", "1\t.04\t")], force)
    with pytest.raises(ValueError, match="unordered"):
        parse(markers, force[:-1] + [force[-2]])


def test_audit_and_pooled_counts_match_all_reported_windows():
    def load(name):
        with Path("reports", name + ".csv").open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    events, details, summary = map(load, ("plates", "plate_edges", "plate_summary"))
    assert (len(events), len(details), len(summary)) == (7 * 9, 4 * 9 * 7, 2 * 9 * 7)
    fields = ("trial", "newtons", "shift_ms")
    windows = {
        tuple(r[k] for k in (*fields, "plate", "start")) for r in events if r["status"] == "ok"
    }
    assert {tuple(r[k] for k in (*fields, "plate", "start")) for r in details} == windows
    assert len(windows) == 36
    for group in summary:
        rows = [r for r in details if all(r[k] == group[k] for k in (*fields, "method"))]
        assert len(rows) == int(group["events"])
        assert len({r["plate"] for r in rows}) == len(rows)
        for k in ("both", "extra", "missed", "neither"):
            assert int(group[k]) == sum(int(r[k]) for r in rows)
        both = int(group["both"])
        assert float(group["iou"]) == pytest.approx(
            both / (both + int(group["extra"]) + int(group["missed"]))
        )
        for edge in ("onset", "release"):
            times = [abs(float(r[edge + "_ms"])) for r in rows if r[edge + "_ms"]]
            assert len(times) + int(group[edge + "_missing"]) == len(rows)
            if times:
                assert float(group[edge + "_mae_ms"]) == pytest.approx(np.mean(times), abs=1.1e-8)
            else:
                assert not group[edge + "_mae_ms"]


def test_point_estimates_validate_scalar_parameters():
    for params in (
        {"fps": "60"},
        {"fps": True},
        {"fps": 30, "floor": [0]},
        {"fps": 60, "min_seconds": False},
    ):
        with pytest.raises(ValueError):
            point_support([0.0, 0.0, 1.0], **params)
