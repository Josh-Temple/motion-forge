import csv
import json
from pathlib import Path

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge.cli import main
from motion_forge.gait import cycles, footprint, gait
from motion_forge.multiped import example
from motion_forge.rigging import place
from research.spotlight import LEGS, clip_data
from research.tripod import LAGS, TIPS


def test_timing_is_circular_and_independent_of_scale_and_offset():
    t = np.arange(800) / 100
    analytic = np.array([0, 0.1, 0.5, 0.98])
    forward = np.cos(2 * np.pi * (t[:, None] - analytic))
    names = list("ABCD")
    result = cycles(forward * [0.1, 0.7, 0.5, 2] + 25, 100, names, [0.7, 1.3])
    values = list(result["limbs"].values())
    assert_allclose([v["lag_turns"] for v in values], analytic, atol=1e-9)
    for v in values:
        assert v["period_median_s"] == 1
        assert v["forward_fraction_median"] == 0.5
        assert v["concentration"] == pytest.approx(1)


def test_stationary_short_or_invalid_trajectories():
    fixed = np.zeros((100, 2))
    result = cycles(fixed, 60, ["a", "b"], (0.5, 1))
    assert result["limbs"]["a"]["complete_cycles"] == 0
    assert result["limbs"]["b"]["lag_turns"] is None
    for bad in (fixed[:5], fixed + np.nan, fixed.T, fixed[:, 0]):
        with pytest.raises(ValueError):
            cycles(bad, 60, ["a", "b"], (0.5, 1))
    for bounds in ((0.01, 1), (1, 0.5), [1, np.inf], [0.2]):
        with pytest.raises(ValueError):
            cycles(fixed, 60, ["a", "b"], bounds)
    with pytest.raises(ValueError):
        cycles(fixed, 60, ["a", "a"], [0.4, 1])
    # A single complete reference cycle cannot establish repeatability.
    assert gait(example(), TIPS, [0.52, 1.12])["limbs"][TIPS[0]]["lag_turns"] is None


def test_polygon_is_measured_only_with_at_least_three_noncollinear_contacts():
    square = [[-1, 0, -1], [-1, 0, 1], [1, 0, 1], [1, 0, -1]]
    p = np.array([square, square, square, square, square], dtype=float)
    roots = np.array([[0, 0, 0], [1, 8, 0], [1.5, 0, 0], [0, 0, 5], [0, 0, 0]])
    masks = np.ones((5, 4), bool)
    masks[3, :2] = False
    p[4, :, 0] = -1
    assert footprint(roots, p, masks) == {
        "polygon_frames": 3,
        "no_polygon_frames": 2,
        "root_outside_frames": 1,
        "root_min_margin_m": -0.5,
    }
    with pytest.raises(ValueError):
        footprint(roots, p, masks.astype(int))
    assert footprint(roots[3:], p[3:], masks[3:])["root_min_margin_m"] is None


def test_transfer_and_missing_contact_handling():
    a = example(cycles=6, lags=LAGS, duty=0.5)
    b = example(cycles=6, lags=LAGS, duty=0.60)
    bounds = (0.52, 1.12)
    assert gait(a, TIPS, bounds)["footprint"]["no_polygon_frames"] > 0
    result = gait(b, TIPS, bounds)
    assert result["footprint"]["root_min_margin_m"] > 0.065
    assert sum(result["simultaneous_contacts"].values()) == len(b)
    assert_allclose([v["lag_turns"] for v in result["limbs"].values()], LAGS, atol=0.045)
    world = gait(place(b, 0.7, (-2, 4)), TIPS, bounds)
    assert world["limbs"] == result["limbs"]
    assert world["footprint"]["root_min_margin_m"] == pytest.approx(
        result["footprint"]["root_min_margin_m"]
    )
    del b.contacts[TIPS[0]]
    unknown = gait(b, TIPS, bounds)
    assert unknown["footprint"] is None and unknown["simultaneous_contacts"] is None


@pytest.mark.parametrize(
    "params",
    [
        {"lags": [0, 0.5]},
        {"lags": [0.4] * 6},
        {"lags": [0] * 5 + [np.nan]},
        {"duty": 1},
        {"cycles": 0},
    ],
)
def test_bad_programs(params):
    with pytest.raises(ValueError):
        example(**params)


def test_offsets_match_the_published_aggregate_not_an_input_file(tmp_path):
    with Path("reports/spotlight.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2 * 3 * 3 * 6
    chosen = [
        r
        for r in rows
        if r["source"] == "fwdkin_egoxyz" and r["start"] == "330" and r["prominence"] == "0.32"
    ]
    assert [r["leg"] for r in chosen] == list(LEGS)
    assert tuple(round(float(r["lag_turns"]), 2) for r in chosen) == LAGS
    clip = tmp_path / "test.npz"
    with pytest.raises(FileNotFoundError):
        clip_data(clip)
    clip.write_bytes(b"bad")
    with pytest.raises(ValueError):
        clip_data(clip)


def test_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(
        [
            "generate",
            "tripod",
            "--leg-lags",
            *map(str, LAGS),
            "--duty",
            ".60",
            "--cycles",
            "6",
            "-o",
            "six.json",
        ]
    )
    main(
        [
            "report",
            "six.json",
            "--gait",
            *TIPS,
            "--period-range",
            ".52",
            "1.12",
            "-o",
            "result.json",
        ]
    )
    output = json.loads(Path("result.json").read_text())
    assert output["gait"]["footprint"]["polygon_frames"] == 289
    assert output["gait"]["limbs"]["Left0Tip"]["period_median_s"] == 0.8
    for argv in (
        ["report", "six.json", "--gait", *TIPS],
        ["generate", "carry", "--cycles", "2", "-o", "bad.json"],
    ):
        with pytest.raises(SystemExit):
            main(argv)


def test_top_view_fits_and_looks_down_the_vertical():
    from motion_forge.render import project
    from research.tripod import comparison

    assert_allclose(project(np.array([[1, 2, 3]]), "top"), [[3, -1, 2]])
    board = comparison()
    assert board.size == (1200, 800)
    assert board.frames == 72
    for row in board.coords:
        for projected in row:
            assert np.all(projected[..., :2] > 0)
            assert np.all(projected[..., :2] < board.cell)
