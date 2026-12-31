"""Offline study lookup. Loading metadata does not fetch motion files."""

import csv
from importlib.resources import files


def search(query=""):
    words = query.casefold().split()
    with files("motion_forge").joinpath("data/study.csv").open(encoding="utf-8", newline="") as f:
        return [
            row
            for row in csv.DictReader(f)
            if all(
                w in " ".join(row[k] for k in ("action", "take", "role", "description")).casefold()
                for w in words
            )
        ]
