"""Local leg rotation editing. Supplied stance frames remain fixed."""

from dataclasses import asdict

import numpy as np

from .kinematics import solve_two_bone
from .metrics import infer_contacts, norm
from .rotation import angle, inv, mul, unit
from .support import _ancestors


def _project(delta, free, reference, bound):
    """Reduce second-difference violations while leaving locked frames alone.

    Projection of each triple onto ||D2 (reference + delta)|| <= bound.
    The minimum-norm correction is D2^T * excess / ||D2_free||², where D2
    is [1,-2,1] restricted to free frames. Disjoint triples can run together.
    The pass count is finite. Feasibility is checked again after IK.
    """
    change = delta * free[:, None]
    old = np.diff(reference, n=2, axis=0)
    for _ in range(6):
        done = True
        for start in range(3):
            t = np.arange(start, len(delta) - 2, 3)
            samples = t[:, None] + np.arange(3)
            weights = [1, -2, 1] * free[samples]
            y = old[t] + (weights[..., None] * change[samples]).sum(axis=1)
            lengths = norm(y)
            error = np.maximum(0, lengths - bound)
            if error.max(initial=0) <= 1e-11:
                continue
            done = False
            divisor = np.maximum(lengths, 1e-12) * np.maximum(1, (weights**2).sum(axis=1))
            change[samples] -= weights[..., None] * (y * (error / divisor)[:, None])[:, None, :]
        if done:
            break
    return change


def _adjust(clip, xyz, world, spec, locked, cap, spread):
    """Request a small change of bend along the existing hip-to-ankle ray."""
    rig = clip.rig
    a, b, tip = spec.limb.indices(rig)
    ab = xyz[:, b] - xyz[:, a]
    bc = xyz[:, tip] - xyz[:, b]
    u, v = norm(ab), norm(bc)
    cosine = np.clip((ab * bc).sum(axis=1) / (u * v), -1, 1)
    # A straight or fully folded leg has no reliable bend plane.
    free = ~locked & (abs(cosine) < 1 - 1e-9)
    free[[0, -1]] = False
    if not free.any():
        return
    bend = np.arccos(cosine)[:, None]
    if spread:
        bend += _project(np.zeros_like(bend), free, bend, cap)
    else:
        d = np.diff(bend, n=2, axis=0)
        bend[1:-1] += 0.5 * free[1:-1, None] * (d - np.clip(d, -cap, cap))
    length = np.sqrt(np.maximum(0, u * u + v * v + 2 * u * v * np.cos(bend[:, 0])))
    delta = unit(ab + bc, unit(ab)) * (length - norm(ab + bc))[:, None]
    if norm(delta).max() < 1e-10:
        return
    # Tip orientation stays fixed, so all sole points translate by the
    # same delta if the target can be reached.
    foot = dict.fromkeys((spec.limb.tip, spec.marker, *spec.sole))
    for _ in range(2):
        for name in foot:
            point = xyz[:, rig.index(name)]
            limit = norm(np.diff(point, n=2, axis=0)).max()
            delta = _project(delta, free, point, limit)
    changed = free & (norm(delta) > 1e-9)
    if not changed.any():
        return
    result = solve_two_bone(
        clip,
        spec.limb,
        xyz[:, tip] + delta,
        pole=ab,
        tip_world=None if spec.limb.tip in rig.ends else world[:, tip],
    )
    return changed, result.local


def _propose(clip, specs, masks, peak, xyz, world):
    for spread in (False, True):
        for ratio in (0.9, 0.85, 0.75, 0.5):
            local = clip.local.copy()
            cap = np.deg2rad(peak * ratio) / clip.fps**2
            for spec, mask in zip(specs, masks, strict=True):
                result = _adjust(clip, xyz, world, spec, mask, cap, spread)
                if result is not None:
                    changed, values = result
                    for j in spec.limb.indices(clip.rig):
                        local[changed, j] = values[changed, j]
            yield {"method": "spread" if spread else "centre", "ratio": ratio}, local


def _chains(clip, supports, xyz):
    if (
        not supports
        or len(supports) != len(clip.contacts)
        or {s.marker for s in supports} != clip.contacts.keys()
    ):
        raise ValueError("supply one independent leg per contact mask, including the marker")
    rig = clip.rig
    bases, chains, lengths, soles = set(), [], [], []
    for spec in supports:
        a, b, tip = spec.limb.indices(rig)
        if not a or a in bases:
            raise ValueError("each leg needs a separate non-root base")
        bases.add(a)
        ids = [rig.index(k) for k in (spec.marker, *spec.sole)]
        if not all(tip in _ancestors(rig, j) for j in ids):
            raise ValueError("each marker and sole must be on the tip or its descendants")
        soles.extend(ids)
        chains.append((a, b, tip))
        u, v = norm(xyz[:, a] - xyz[:, b]), norm(xyz[:, b] - xyz[:, tip])
        if min(u.min(), v.min()) < 1e-10:
            raise ValueError("zero-length leg segment")
        lengths.append((u + v).min())
    if any(bases.intersection(_ancestors(rig, rig.parents[j])) for j in bases):
        raise ValueError("expected independent leg branches")
    return chains, soles, float(min(lengths))


def _peaks(clip, xyz):
    delta = mul(inv(clip.local[:-1]), clip.local[1:])
    change = mul(inv(delta[:-1]), delta[1:])
    return {
        "speed_deg_s": np.rad2deg(angle(delta)).max(axis=0, initial=0) * clip.fps,
        "accel_deg_s2": np.rad2deg(angle(change)).max(axis=0, initial=0) * clip.fps**2,
        "velocity_change_m_s": norm(np.diff(xyz, axis=0, n=2)).max(axis=0, initial=0) * clip.fps,
    }


def _summary(peaks, indices):
    return {
        "leg_accel_deg_s2": float(peaks["accel_deg_s2"][indices].max()),
        **{key: float(v.max()) for key, v in peaks.items()},
    }


def smooth_swing(clip, supports, *, floor=0.0, max_edit=None):
    """Compare local rotation filters on unplanted legs without moving stance poses.

    Keep the original motion unless the peak change of angular velocity on
    the specified chains falls by at least 5% within the displacement, rotation
    and clearance budgets. Does not repair sliding or enforce anatomical limits.
    Returns an independent clip and a JSON-compatible audit, including rejected trials.
    """
    return _choose(clip, supports, floor, max_edit, _propose)


def _choose(clip, supports, floor, max_edit, propose):
    supports = tuple(supports)
    xyz, world = clip.fk()
    chains, soles, length = _chains(clip, supports, xyz)
    limit = 0.02 * length if max_edit is None else max_edit
    if not np.isfinite([floor, limit]).all() or limit < 0:
        raise ValueError("finite floor and finite nonnegative max_edit required")
    indices = np.ravel(chains)
    peaks = _peaks(clip, xyz)
    before = _summary(peaks, indices)
    estimate = infer_contacts(clip, clip.contacts, floor)
    inferred = estimate.contacts
    masks = [clip.contacts[s.marker] | inferred[s.marker] for s in supports]
    trials = []
    audit = dict(
        version="motion-forge-swing/1",
        fps=clip.fps,
        frames=len(clip),
        floor_m=floor,
        max_edit_m=limit,
        max_edit_deg=3.0,
        supports=[asdict(s) for s in supports],
        inferred_rule=estimate.meta["contact_rule"],
        contact_method=clip.meta.get("contacts", "provided"),
        input=before,
        trials=trials,
        selected=None,
    )
    best, rank = clip, None
    if len(clip) < 3:
        before.update(leg_accel_deg_s2=None, accel_deg_s2=None, velocity_change_m_s=None)
        if len(clip) == 1:
            before["speed_deg_s"] = None
        audit["status"] = "insufficient_motion"
    elif before["leg_accel_deg_s2"] < 1e-6:
        audit["status"] = "insufficient_motion"
    elif all(mask[1:-1].all() for mask in masks):
        audit["status"] = "no_swing"
    else:
        for settings, local in propose(
            clip, supports, masks, before["leg_accel_deg_s2"], xyz, world
        ):
            candidate = clip.edited(f"swing {settings}", local=local)
            pos = candidate.fk()[0]
            measured = _peaks(candidate, pos)
            record = _summary(measured, indices)
            evaluated = infer_contacts(candidate, clip.contacts, floor).contacts
            distance = norm(xyz - pos)
            frame, joint = np.unravel_index(np.argmax(distance), distance.shape)
            peak = float(distance[frame, joint])
            record.update(
                max_edit_m=peak,
                max_edit_frame=int(frame) if peak > 1e-9 else None,
                max_edit_joint=clip.rig.names[joint] if peak > 1e-9 else None,
                changed_frames=int(np.count_nonzero(distance.max(axis=1) > 1e-9)),
                max_edit_deg=float(np.rad2deg(angle(mul(inv(clip.local), local))).max()),
                penetration_increase_m=float(
                    np.maximum(0, np.minimum(floor, xyz[:, soles, 1]) - pos[:, soles, 1]).max()
                ),
                inferred_flips=sum(
                    int(np.count_nonzero(evaluated[k] != v)) for k, v in inferred.items()
                ),
            )
            rejected = []
            if record["leg_accel_deg_s2"] > 0.95 * before["leg_accel_deg_s2"]:
                rejected.append("insufficient_reduction")
            regressions = {}
            for key in measured:
                worse = np.flatnonzero(measured[key] > peaks[key] + 1e-7)
                if len(worse):
                    rejected.append(key)
                    regressions[key] = {
                        clip.rig.names[j]: [float(peaks[key][j]), float(measured[key][j])]
                        for j in worse
                    }
            for key, bound in (
                ("max_edit_m", limit),
                ("max_edit_deg", 3.0),
                ("penetration_increase_m", 1e-8),
                ("inferred_flips", 0),
            ):
                if record[key] > bound:
                    rejected.append(key)
            trials.append(
                dict(settings=settings, metrics=record, rejected=rejected, increased=regressions)
            )
            cost = (record["leg_accel_deg_s2"], record["max_edit_m"])
            if not rejected and (rank is None or cost < rank):
                best, rank = candidate, cost
                audit["selected"] = len(trials) - 1
        audit["status"] = "kept_input" if rank is None else "smoothed"
    audit["output"] = (
        before.copy()
        if rank is None
        else {k: trials[audit["selected"]]["metrics"][k] for k in before}
    )
    return best.edited(f"swing {audit['status']} floor={floor} max_edit={limit}"), audit
