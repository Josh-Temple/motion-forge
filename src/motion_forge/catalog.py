"""Offline study lookup. Loading metadata does not fetch motion files."""

import csv
from importlib.resources import files

from .authoring import ACTIONS


def search(query=""):
    words = query.casefold().split()

    def matches(row):
        fields = (row[k] for k in ("action", "take", "role", "description"))
        haystack = " ".join((*fields, ACTIONS[row["action"]][1])).casefold()
        return all(w in haystack for w in words)

    with files("motion_forge").joinpath("data/study.csv").open(encoding="utf-8", newline="") as f:
        return [row for row in csv.DictReader(f) if matches(row)]
