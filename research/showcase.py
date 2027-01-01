"""Make the extra authored rig examples, viewer contact timelines, and a fair A/B excerpt."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from examples.carry_sequence import build as carry_sequence
from motion_forge import load, save
from motion_forge.authoring import ACTIONS, generate
from motion_forge.composition import compose
from motion_forge.kinematics import runs
from motion_forge.multiped import example
from motion_forge.render import timed_board, video

PLAN = Path("examples/turn_run.plan.json")
NEW = ("turn_run", "quadruped", "tripod")


def versions():
    plan = json.loads(PLAN.read_text("utf-8"))
    base, initial = compose({**plan, "overlap_s": 0.30})
    result, final = compose(plan)
    return base, result, initial, final


def comparison(clips=None):
    """4.75 to 6.75 s of both results, real time. The initial pose is shared."""
    clips = versions()[:2] if clips is None else clips
    region = [clip.crop(285, 406) for clip in clips]
    return timed_board(region, cell=(480, 300), fps=60, human=True)


def material(sequence):
    return {
        **{name: generate(name) for name in ACTIONS},
        "sequence": carry_sequence()[1],
        "turn_run": sequence,
        "quadruped": example(2),
        "tripod": example(3),
    }


def support_data(clips):
    """Only scheduled contacts get a band. BVH End Sites acquire parent-based names."""
    data = {}
    for key, clip in clips.items():
        if not clip.sources or any(s["kind"] != "procedural" for s in clip.sources):
            raise ValueError("only authored clips belong in the public support table")
        path = Path("assets", key + ".bvh")
        packed = load(path)
        names = {}
        for i, joint in enumerate(clip.rig.names):
            if joint in clip.rig.ends:
                joint_in_bvh = clip.rig.names[clip.rig.parents[i]] + "__end"
            else:
                joint_in_bvh = joint
            names[joint] = joint_in_bvh
        indices = [packed.rig.index(names[joint]) for joint in clip.rig.names]
        np.testing.assert_allclose(packed.fps, clip.fps, rtol=0, atol=1e-8)
        np.testing.assert_allclose(packed.fk()[0][:, indices], clip.fk()[0], rtol=0, atol=1e-8)
        data[key] = dict(
            frames=len(clip),
            tracks={names[k]: runs(mask).tolist() for k, mask in clip.contacts.items()},
            aliases={v: k for k, v in names.items() if k != v},
            sources=clip.sources,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    return data


def summary(audit):
    return {
        k: audit[k]
        for k in (
            "plan",
            "segments",
            "stills",
            "joins",
            "warnings",
            "quality",
            "sole_penetration_max_m",
        )
    } | {"transitions": [d["final"] for d in audit["decisions"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", action="store_true")
    args = parser.parse_args()
    base, result, initial, final = versions()
    clips = material(result)
    for key in NEW:
        save(clips[key], Path("assets", key + ".bvh"))
    data = support_data(clips)
    Path("viewer/support.js").write_text(
        "const planned=" + json.dumps(data, separators=(",", ":")) + ";\n", "utf-8"
    )
    Path("reports/turn_run.json").write_text(
        json.dumps({"fixed": summary(initial), "chosen": summary(final)}, indent=2, allow_nan=False)
        + "\n",
        "utf-8",
    )
    if args.video:
        video(comparison([base, result]), "viewer/media/turn_run.mp4")
    print(len(data), "authored BVHs with verified joint positions and support intervals")


if __name__ == "__main__":
    main()
