"""Synthetic only. No reviews by people are needed for these tests."""

import json
from copy import deepcopy

import pytest

from motion_forge.authoring import ACTIONS
from research.ratings import summarize


def fixture():
    keys = list(ACTIONS)
    return {
        "protocol": "motion-forge-review/1",
        "stimuli": "phase01-ab-1",
        "fps": 30,
        "speed": 1,
        "answers": [
            dict(
                action=k,
                pair=pair,
                views=["side"],
                description="test response",
                preference="1",
                confidence="medium",
            )
            for k, pair in zip(
                keys + [keys[0], keys[5]], ["AB"] * 5 + ["BA"] * 5 + ["AA", "BB"], strict=True
            )
        ],
    }


def test_counts_by_candidate_and_position_are_separate():
    one = fixture()
    other = deepcopy(one)
    other["answers"][0].update(preference="2", confidence="high")
    other["answers"][9].update(preference="unsure", confidence="low")
    result = summarize([one, other])
    assert result["sessions"] == 2
    assert "test response" not in json.dumps(result)
    first, *_, last = result["preferences_by_action"].values()
    assert first == {"A": 1, "B": 1, "unsure": 0}
    assert last == {"A": 0, "B": 1, "unsure": 1}
    assert result["primary_confidence"]["B"] == {"high": 1, "medium": 9, "low": 0}
    assert result["position_counts_by_pair"]["AA"] == {"1": 2, "2": 0, "unsure": 0}
    assert result["position_counts_by_pair"]["BA"] == {"1": 9, "2": 0, "unsure": 1}


@pytest.mark.parametrize(
    "change",
    [
        {"action": "unknown"},
        {"pair": "BA"},
        {"views": []},
        {"views": ["side", "bad"]},
        {"description": " "},
        {"preference": 2},
        {"confidence": 0.9},
    ],
)
def test_invalid_answer_rejected(change):
    one = fixture()
    one["answers"][0].update(change)
    with pytest.raises(ValueError):
        summarize([one])


def test_check_session_structure():
    for bad in ([], [fixture(), fixture()], [fixture() | {"speed": True}]):
        with pytest.raises(ValueError):
            summarize(bad)
    one = fixture()
    rows = one["answers"]
    rows[0], rows[-1] = rows[-1], rows[0]
    with pytest.raises(ValueError, match="adjacent"):
        summarize([one])
    rows.pop()
    with pytest.raises(ValueError, match="12 answers"):
        summarize([one])
