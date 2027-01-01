"""Check the effect of local swing smoothing on task constraints and motion peaks."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.sparse import diags, eye
from scipy.sparse.linalg import spsolve

from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.kinematics import Limb
from motion_forge.metrics import infer_contacts, norm, quality
from motion_forge.multiped import example
from motion_forge.render import VIEWS, Board, Wire, video, wire
from motion_forge.rotation import angle, inv, mul, unit
from motion_forge.support import Support
from motion_forge.swing import _choose, smooth_swing

from .corpus import write_rows


def _filter(q, free, scale, order):
    """Solve quadratic temporal regularization, then project back to unit S³.

    q is [time, joint, xyzw]. Unwrap signs before taking Euclidean differences,
    retain both endpoints, and eliminate all fixed samples from the system.
    """
    free = np.asarray(free, bool).copy()
    free[[0, -1]] = False
    n = len(q)
    if not free.any():
        return q.copy()
    dots = (q[:-1] * q[1:]).sum(-1, keepdims=True)
    signs = np.ones_like(q[..., :1])
    signs[1:] = np.cumprod(np.where(dots < 0, -1, 1), axis=0)
    x = (q * signs).reshape(n, -1)
    coeffs = [1.0, -2.0, 1.0] if order == 2 else [-1.0, 1.0]
    d = diags(coeffs, range(order + 1), shape=(n - order, n))
    h = (eye(n) + scale ** (2 * order) * (d.T @ d)).tocsr()[free]
    rhs = x[free] - h[:, ~free] @ x[~free]
    solved = spsolve(h[:, free].tocsc(), rhs).reshape(-1, q.shape[1], 4)
    result = q.copy()
    result[free] = unit(solved) * signs[free]
    return result


def measurements(action, name, source, result, supports):
    original = source.fk()[0]
    pos = result.fk()[0]
    delta = norm(pos - original)
    stances = [delta[mask, source.rig.index(k)] for k, mask in source.contacts.items()]
    sole = [source.rig.index(k) for spec in supports for k in (spec.marker, *spec.sole)]
    estimated = infer_contacts(result, source.contacts)
    before = infer_contacts(source, source.contacts)
    changed = sum(np.count_nonzero(v != before.contacts[k]) for k, v in estimated.contacts.items())
    q = quality(result)
    return dict(
        action=action,
        fps=source.fps,
        method=name,
        angular_peak_deg_s=q["angular_peak_deg_s"],
        angular_accel_peak_deg_s2=q["angular_accel_peak_deg_s2"],
        velocity_change_m_s=norm(np.diff(pos, n=2, axis=0)).max() * source.fps,
        planned_slide_m_s=q["slide_mean_m_s"],
        planned_drift_m=max(shift.max(initial=0) for shift in stances),
        sole_penetration_m=max(0.0, -pos[:, sole, 1].min()),
        max_edit_m=delta.max(),
        max_edit_deg=np.rad2deg(angle(mul(inv(source.local), result.local))).max(),
        inferred_flips=changed,
        inferred_slide_m_s=quality(estimated)["slide_mean_m_s"],
    )


def initial():
    for action in ACTIONS:
        c = generate(action)
        yield measurements(action, "input", c, c, SUPPORTS)
        for lock in (False, True):
            local = c.local.copy()
            for spec in SUPPORTS:
                ids = spec.limb.indices(c.rig)
                free = ~c.contacts[spec.marker] if lock else np.ones(len(c), bool)
                local[:, ids] = _filter(c.local[:, ids], free, 0.02 * c.fps, 2)
            result = c.edited("unrestricted smoothing test", local=local)
            yield measurements(action, "lock" if lock else "free", c, result, SUPPORTS)


def filters(clip, specs, masks, peak, xyz, world):
    """Ablation with the same rejection criteria, no IK or velocity projection."""
    for order in (1, 2):
        for seconds in (0.008, 0.012, 0.016, 0.02, 0.028):
            local = clip.local.copy()
            for spec, mask in zip(specs, masks, strict=True):
                ids = spec.limb.indices(clip.rig)
                local[:, ids] = _filter(clip.local[:, ids], ~mask, seconds * clip.fps, order)
            yield {"method": f"diff{order}", "seconds": seconds}, local


def trials(action, audit):
    for i, trial in enumerate(audit["trials"]):
        settings = trial["settings"]
        yield dict(
            action=action,
            fps=audit["fps"],
            method=settings["method"],
            seconds=settings.get("seconds"),
            ratio=settings.get("ratio"),
            selected=int(i == audit["selected"]),
            rejected="|".join(trial["rejected"]),
            regressions="|".join(
                f"{key}:{joint}:{x:.6f}/{y:.6f}"
                for key, table in trial["increased"].items()
                for joint, (x, y) in table.items()
            ),
            **trial["metrics"],
        )


def clips(fps):
    for action in ACTIONS:
        yield action, generate(action, fps=fps), SUPPORTS
    for name, count in (("quadruped", 2), ("tripod", 3)):
        c = example(count, fps=fps)
        legs = tuple(Support(Limb(k[:-3] + "Base", k[:-3] + "Hinge", k), k) for k in c.contacts)
        yield name, c, legs


def run():
    comparison, rows = [], []
    for fps in (60, 30, 120):
        for action, c, specs in clips(fps):
            if action in ACTIONS and fps == 60:
                _, base = _choose(c, specs, 0.0, None, filters)
                comparison.extend(trials(action, base))
            result, audit = smooth_swing(c, specs)
            comparison.extend(trials(action, audit))
            row = measurements(action, audit["status"], c, result, specs)
            row.update(
                **{"input_" + k: v for k, v in audit["input"].items()},
                leg_accel_deg_s2=audit["output"]["leg_accel_deg_s2"],
                selected=audit["selected"],
                accepted=sum(not r["rejected"] for r in audit["trials"]),
            )
            assert row["planned_drift_m"] < 1e-8 and not row["inferred_flips"]
            assert row["max_edit_m"] <= audit["max_edit_m"] and row["max_edit_deg"] <= 3
            print(
                fps,
                action,
                row["method"],
                row["selected"],
                round(row["leg_accel_deg_s2"] / row["input_leg_accel_deg_s2"], 3),
                flush=True,
            )
            rows.append(row)
    write_rows(Path("reports/swing_trials.csv"), comparison)
    write_rows(Path("reports/swing.csv"), rows)


def windows():
    for action, centre in (("run_brake", 33), ("jump_land", 83), ("stumble", 37)):
        source = generate(action)
        result, audit = smooth_swing(source, SUPPORTS)
        delta = norm(result.fk()[0] - source.fk()[0])
        if audit["status"] != "smoothed" or np.argmax(delta.max(axis=1)) != centre:
            raise ValueError(f"check swing comparison window and viewer links for {action}")
        yield action, centre, source, result


def details():
    """Side projections in mm. The input knee is the common origin in both views."""
    for i, (action, centre, source, result) in enumerate(windows()):
        before, after = source.fk()[0][centre], result.fk()[0][centre]
        delta = norm(after - before)
        spec = max(SUPPORTS, key=lambda s: delta[source.rig.index(s.limb.middle)])
        a, b, c = spec.limb.indices(source.rig)
        if delta[b] < delta.max() - 1e-8:
            raise ValueError("the peak edit was not a knee")
        tracks = []
        for pose in (before, after):
            xyz = (pose[[a, b, c]] - before[b]) * 1000
            tracks.append((xyz[:, [2, 1]] * [1, -1]).round(5).tolist())
        yield dict(
            action=action,
            source_frame=centre,
            frame=40 * i + 20,
            joint=spec.limb.middle,
            offset_mm=round(float(delta[b]) * 1000, 5),
            side_mm=tracks,
        )


def comparison():
    """Show forty 60 Hz frames per action, keeping every sample around the peak edit."""
    columns = [[], []]
    for _, centre, source, result in windows():
        origin = source.root[centre] * [1, 0, 1]
        for parts, c in zip(columns, (source, result), strict=True):
            frame = wire(c.crop(centre - 20, centre + 20))
            # Keep the hips, legs and heel/toe end sites, which precede the spine.
            n = c.rig.index("Spine")
            edges = [(a, b) for a, b in frame.edges if b < n]
            parts.append(frame.points[:, :n] - origin)
    return Board(
        [Wire(np.concatenate(col), edges, frame.colors[:n]) for col in columns],
        tuple(VIEWS),
        cell=(600, 340),
        fps=60,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, help="optional path for the 60 fps leg comparison")
    opts = parser.parse_args()
    if opts.video:
        video(comparison(), opts.video)
    Path("reports/knee_detail.json").write_text(
        json.dumps(list(details()), indent=2) + "\n", encoding="utf-8"
    )
    write_rows(Path("reports/swing_initial.csv"), list(initial()))
    run()
