"""The browser reuses two compatible originals and replaces only changed channels."""

import json

import numpy as np
import pytest

from motion_forge import bvh
from motion_forge.authoring import ACTIONS
from motion_forge.composition import compose
from motion_forge.kinematics import runs
from motion_forge.recipe import parse
from research.pair_bank import DIRECTORY, chosen_rows, expand, samples


def original(name):
    from pathlib import Path

    return Path("assets", name + ".bvh").read_text("utf-8")


def test_released_choices_and_labels_agree_with_every_studied_pair():
    data = {key: json.loads((DIRECTORY / f"{key}.json").read_text("utf-8")) for key in ACTIONS}
    assert all(set(targets) == set(ACTIONS) - {first} for first, targets in data.items())
    count = 0
    for (left, right), initial, selected, trials in chosen_rows():
        entry = data[left][right]
        assert entry["trials"] == trials
        variants = entry["variants"]
        count += len(variants)
        assert len(variants) == (1 if initial == selected else 2)
        for ref, item in ((initial, variants[0]), (selected, variants[-1])):
            assert item["frames"] == int(ref["frames"])
            assert item["overlap"] == int(ref["overlap"])
            assert item["travel"] == ref["travel"]
            assert item["heel"] == bool(int(ref["leveled_samples"]))
            assert item["peak"] == pytest.approx(float(ref["peak_m_s"]), abs=1e-6)
            assert set(item["tracks"]) == {"LeftToeBase", "RightToeBase"}
            assert all(
                0 <= col < 66 and 0 <= lo <= item["frames"] - len(values)
                for col, lo, values in item["patch"]
            )
    assert count == 151


@pytest.mark.parametrize(
    "left,right",
    [
        ("walk_stop", "run_brake"),
        ("stumble", "weary"),
        ("notice_turn", "weary"),
        ("pickup", "carry"),
        ("walk_stop", "jump_land"),
    ],
)
def test_rebuild_chosen_pair_from_distributed_bvh(left, right):
    item = json.loads((DIRECTORY / f"{left}.json").read_text())[right]["variants"][-1]
    a, b = original(left), original(right)
    ref = np.concatenate([samples(a)[: -item["overlap"]], samples(b)])
    actual = expand(ref, item["patch"])
    expected, report = compose(parse(left + "→" + right))
    assert item["warnings"] == [w.removeprefix("join 1: ") for w in report["warnings"]]
    assert item["tracks"] == {k: runs(mask).tolist() for k, mask in expected.contacts.items()}
    np.testing.assert_allclose(actual, samples(bvh.dumps(expected)), rtol=0, atol=5.1e-9)
