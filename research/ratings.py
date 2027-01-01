"""Validate local review exports and count preferences. No text or personal IDs in output."""

import argparse
import json
from collections import Counter
from pathlib import Path

from motion_forge.authoring import ACTIONS

PAIRS = {"AB": 5, "BA": 5, "AA": 1, "BB": 1}
VIEWS = ("front", "side", "oblique")
PREFERENCES = ("1", "2", "unsure")
CONFIDENCE = ("low", "medium", "high")


def validate(data):
    """Accept a complete, balanced session of the Phase 01 original A/B videos."""
    if (
        not isinstance(data, dict)
        or data.get("protocol") != "motion-forge-review/1"
        or data.get("stimuli") != "phase01-ab-1"
        or data.get("fps") != 30
        or type(data.get("speed")) not in (float, int)
        or data.get("speed") != 1
    ):
        raise ValueError("expected Phase 01 trial set at 30 fps and normal speed")
    rows = data.get("answers")
    if not isinstance(rows, list) or len(rows) != sum(PAIRS.values()):
        raise ValueError("expected 12 answers")
    pairs, primary, controls = Counter(), set(), set()
    previous = None
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"invalid answer at trial {index}")
        action, pair = row.get("action"), row.get("pair")
        description, views = row.get("description"), row.get("views")
        if (
            not isinstance(action, str)
            or action not in ACTIONS
            or not isinstance(pair, str)
            or pair not in PAIRS
            or row.get("confidence") not in CONFIDENCE
            or row.get("preference") not in PREFERENCES
            or not isinstance(description, str)
            or not description.strip()
            or len(description) > 180
            or not isinstance(views, list)
            or not views
            or not all(v in VIEWS for v in views)
        ):
            raise ValueError(f"invalid answer at trial {index}")
        if action == previous:
            raise ValueError("adjacent trials have identical action")
        previous = action
        (controls if pair in ("AA", "BB") else primary).add(action)
        pairs[pair] += 1
    if pairs != PAIRS or primary != set(ACTIONS) or len(controls) != 2:
        raise ValueError("unbalanced pairs, repeated actions or missing controls")
    return rows


def summarize(sessions):
    """Count original/revised choices separately from screen position and controls."""
    choices = {k: dict.fromkeys(("A", "B", "unsure"), 0) for k in ACTIONS}
    positions = {k: dict.fromkeys(PREFERENCES, 0) for k in PAIRS}
    confidence = {k: dict.fromkeys(CONFIDENCE, 0) for k in ("A", "B", "unsure")}
    seen = set()
    for session in sessions:
        rows = validate(session)
        key = json.dumps(rows, sort_keys=True)
        if key in seen:
            raise ValueError("duplicate answer set")
        seen.add(key)
        for row in rows:
            pair, selected = row["pair"], row["preference"]
            positions[pair][selected] += 1
            if pair in ("AA", "BB"):
                continue
            choice = pair[int(selected) - 1] if selected != "unsure" else selected
            choices[row["action"]][choice] += 1
            confidence[choice][row["confidence"]] += 1
    if not seen:
        raise ValueError("no complete sessions")
    return {
        "sessions": len(seen),
        "preferences_by_action": choices,
        "primary_confidence": confidence,
        "position_counts_by_pair": positions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        result = summarize(json.loads(f.read_text(encoding="utf-8")) for f in args.files)
    except (ValueError, OSError) as e:
        parser.error(str(e))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
