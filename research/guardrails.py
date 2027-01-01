"""Compare decisions on designed clips, edits and multi-leg controls without mocap."""

from collections import Counter
from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.kinematics import Limb
from motion_forge.multiped import example
from motion_forge.refine import refine
from motion_forge.support import Support
from motion_forge.timeline import retime, stride

from .corpus import write_rows


def cases():
    for action in ACTIONS:
        c = generate(action)
        yield action, "control", c, SUPPORTS
        yield action, "block", generate(action, stage="block"), SUPPORTS
        if np.ptp(c.root[:, [0, 2]], axis=0).max() >= 0.6:
            for factor in (0.85, 1.15):
                yield action, f"stride_{factor}", stride(c, factor), SUPPORTS
        yield action, "retime_24", retime(c, fps=24), SUPPORTS
    for n, action in ((2, "quadruped"), (3, "tripod")):
        c = example(n)
        specs = tuple(Support(Limb(k[:-3] + "Base", k[:-3] + "Hinge", k), k) for k in c.contacts)
        yield action, "control", c, specs
        for factor in (0.85, 1.15):
            yield action, f"stride_{factor}", stride(c, factor), specs


def main():
    results = []
    for action, task, c, specs in cases():
        out, audit = refine(c, specs)
        np.testing.assert_allclose(c.root[:, [0, 2]], out.root[:, [0, 2]], rtol=0, atol=1e-10)
        for k in c.contacts:
            np.testing.assert_array_equal(c.contacts[k], out.contacts[k])
        trials = audit["trials"]
        ix = audit["selected"]
        reasons = Counter(k for t in trials for k in t["rejected"])
        row = dict(
            action=action,
            task=task,
            fps=c.fps,
            status=audit["status"],
            trials=len(trials),
            eligible=sum(not t["rejected"] for t in trials),
            smoothing_s=trials[ix]["settings"]["smoothing"] if ix is not None else None,
            preserve_swing=trials[ix]["settings"]["preserve_swing"] if ix is not None else None,
            reserve_deg=trials[ix]["settings"]["reserve"] if ix is not None else None,
            rejected=" ".join(f"{k}({v})" for k, v in reasons.most_common()),
        )
        for part in ("input", "output"):
            row.update({f"{part}_{k}": v for k, v in audit[part].items()})
        results.append(row)
    write_rows(Path("reports/refine.csv"), results)
    print(Counter((r["task"], r["status"]) for r in results))


if __name__ == "__main__":
    main()
