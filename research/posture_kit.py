"""Package only the two authored rotation studies, without external trajectories."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from motion_forge import load, save
from motion_forge.authoring import generate
from motion_forge.render import timed_board

from .check_video import verify_board
from .corpus import write_rows
from .posture import apply, windows
from .posture_balance import FIRST, authored

INPUTS = {
    "README.md": Path("assets/POSTURE.md"),
    "rotations.json": Path("examples/posture.json"),
    **{a + ".mp4": Path("viewer/media/posture_" + a + ".mp4") for a in FIRST},
}
FILES = frozenset([*INPUTS, "checks.csv", *(a + ext for a in FIRST for ext in (".json", ".bvh"))])


def studies(plans, checks):
    if plans.keys() != FIRST.keys():
        raise ValueError("wrong posture plans")
    for action in FIRST:
        original = generate(action)
        first = apply(original, windows(action, *FIRST[action]), "quintic")
        edited = apply(original, plans[action], "quintic")
        for version, c in [("original", original), ("first", first), ("edited", edited)]:
            checks.append(dict(action=action, version=version, **authored(c, original)))
        yield action, original, first, edited


def verify(path):
    with ZipFile(path) as archive:
        if (
            set(archive.namelist()) != FILES
            or len(archive.namelist()) != len(FILES)
            or archive.testzip()
        ):
            raise ValueError("unexpected or damaged posture kit")
        for name, src in INPUTS.items():
            if archive.read(name) != src.read_bytes():
                raise ValueError(f"changed posture input {name}")
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            plans = json.loads(archive.read("rotations.json"))
            checks = []
            for action, _, _, edited in studies(plans, checks):
                for ext in (".bvh", ".json"):
                    file = folder / (action + ext)
                    file.write_bytes(archive.read(file.name))
                    c = load(file)
                    if abs(c.fps - 60) > 1e-5 or c.rig.names != edited.rig.names:
                        raise ValueError(f"wrong skeleton or timing in {file.name}")
                    np.testing.assert_allclose(c.fk()[0], edited.fk()[0], atol=1e-9, rtol=0)
                    left, right = c.fk()[1], edited.fk()[1]
                    np.testing.assert_allclose(
                        np.abs((left * right).sum(-1)), 1, atol=1e-12, rtol=0
                    )
                    if ext == ".json":
                        if (
                            c.meta != edited.meta
                            or c.sources != edited.sources
                            or c.contacts.keys() != edited.contacts.keys()
                        ):
                            raise ValueError("missing edit provenance")
                        for name, track in c.contacts.items():
                            np.testing.assert_array_equal(track, edited.contacts[name])
            write_rows(folder / "checks.csv", checks)
            if archive.read("checks.csv") != (folder / "checks.csv").read_bytes():
                raise ValueError("incorrect posture measurements")


def package(output):
    output = Path(output)
    if output.exists() or output.suffix != ".zip":
        raise ValueError("choose a new ZIP destination")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp)
        for name, src in INPUTS.items():
            if src.is_symlink() or not src.is_file():
                raise ValueError(f"expected a regular posture input {src}")
            (folder / name).write_bytes(src.read_bytes())
        plans = json.loads((folder / "rotations.json").read_text("utf8"))
        checks = []
        for action, original, first, edited in studies(plans, checks):
            for ext in (".bvh", ".json"):
                save(edited, folder / (action + ext))
            board = timed_board([original, first, edited], fps=60, human=True)
            verify_board(action, "", folder, board, original.duration)
        write_rows(folder / "checks.csv", checks)
        trial = folder / "kit.zip"
        with ZipFile(trial, "w") as archive:
            for name in sorted(FILES):
                info = ZipInfo(name)
                info.external_attr = 0o100644 << 16
                archive.writestr(info, (folder / name).read_bytes(), compress_type=ZIP_DEFLATED)
        verify(trial)
        trial.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
