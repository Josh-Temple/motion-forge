"""Generate all original motions locally. The dataset is not an input."""

import argparse
from pathlib import Path

import numpy as np

from motion_forge import save
from motion_forge.authoring import ACTIONS, generate
from motion_forge.bvh import dumps, loads
from motion_forge.metrics import human_features, infer_contacts, quality, support_metrics

from .corpus import MARKERS, write_rows


def evaluate(action, stage):
    c = generate(action, stage=stage)
    p = c.fk()[0]
    inferred = support_metrics(infer_contacts(c, MARKERS), p)
    foot_ids = [
        c.rig.index(s + k) for s in ("Left", "Right") for k in ("ToeBase", "ToeBase__end", "Heel")
    ]
    return c, dict(
        action=action,
        stage=stage,
        **quality(c),
        **human_features(c),
        all_foot_penetration_m=float(max(0.0, -p[:, foot_ids, 1].min())),
        inferred_support_pairs=inferred["support_pairs"],
        inferred_slide_m_s=inferred["slide_mean_m_s"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=Path("reports/authored.csv"))
    parser.add_argument("--assets", action="store_true")
    args = parser.parse_args()
    rows = []
    for action in ACTIONS:
        for stage in ("block", "pin", "final"):
            c, row = evaluate(action, stage)
            rows.append(row)
            if args.assets and stage == "final":
                dest = Path("assets") / (action + ".bvh")
                dest.parent.mkdir(exist_ok=True)
                ref = c.fk()[0]
                back = loads(dumps(c))
                ix = [back.rig.index(name) for name in c.rig.names]
                np.testing.assert_allclose(back.fk()[0][:, ix], ref, rtol=0, atol=1e-8)
                save(c, dest)
    write_rows(args.csv, rows)


if __name__ == "__main__":
    main()
