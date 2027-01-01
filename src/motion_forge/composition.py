"""Assemble a validated plan, measure actual joins, and preserve a decision trail."""

import numpy as np

from .authoring import SUPPORTS, Tuning, generate
from .joining import assess_join, rejection_reasons, source_peaks, transition_warnings
from .kinematics import runs
from .metrics import norm, quality, transition
from .recipe import validate
from .rigging import mirror
from .rotation import angle, between, inv, mul, rotate
from .support import stabilize
from .timeline import join, retime, stride


def _author(step, fps):
    c = generate(step["action"], fps=fps, tuning=Tuning(**step["tuning"]))
    if step["speed"] != 1:
        c = retime(c, speed=step["speed"])
    if step["stride"] != 1:
        c = stride(c, step["stride"])
    if step["mirror"]:
        pairs = [(k, "Right" + k[4:]) for k in c.rig.names if k.startswith("Left")]
        c = mirror(c, pairs)
    if step["speed"] != 1 or step["stride"] != 1:
        c = stabilize(c, SUPPORTS, preserve_swing=True)
    if step["hold_s"] and not all(track[-1] for track in c.contacts.values()):
        raise ValueError(f"{step['action']}: 両足が接地する終端に限り静止できます")
    return c


def _heading(c):
    # These plans use the authored mannequin, whose root rest rotation is identity.
    v = rotate(c.local[-1, 0], [0, 0, 1])
    if np.hypot(v[0], v[2]) < 1e-6:
        raise ValueError("no horizontal heading at the join")
    return float(np.arctan2(v[0], v[2]))


def _select(c, indices, operation):
    return c.edited(
        operation,
        local=c.local[indices],
        translations=c.translations[indices],
        contacts={k: v[indices] for k, v in c.contacts.items()},
    )


def _append_still(c, count):
    if not count:
        return c
    frames = np.minimum(np.arange(len(c) + count), len(c) - 1)
    return _select(c, frames, f"hold {count} samples")


def _lock_stills(c, stills):
    # The reach solver can lower a stance even outside the overlap. Freeze at the
    # corrected departure pose and recompute all earlier boundaries after each join.
    if not stills:
        return c
    frames = np.arange(len(c))
    for first, last in stills:
        frames[first:last] = last
    return _select(c, frames, "lock requested stills")


def _sizes(a, b, fps, requested):
    limit = min(len(a), len(b)) // 3
    if requested != "auto":
        n = round(fps * requested)
        if n > limit:
            raise ValueError(f"overlap too long for these steps (maximum {limit} samples)")
        return [n]
    sizes = [min(limit, round(fps * x)) for x in (0.3, 0.2, 0.4, 0.5, 0.6)]
    if min(sizes) < 3:
        raise ValueError("too few frames to join these steps")
    return list(dict.fromkeys(sizes))


def short_swings(clip, start, stop):
    """Brief gaps flanked by two planned stances, touching this overlap."""
    events = []
    for marker, mask in clip.contacts.items():
        for lo, hi in runs(~mask):
            if not lo or hi == len(clip) or lo >= stop or hi <= start or hi - lo >= 0.08 * clip.fps:
                continue
            events.append(dict(marker=marker, start=int(lo), stop=int(hi)))
    return events


def _level_heels(c, start, stop):
    """Correct only a slight downward heel tilt at a supported toe on our mannequin."""
    xyz, world = c.fk()
    local = c.local.copy()
    count, peak = 0, 0.0
    for side in ("Left", "Right"):
        ankle = c.rig.index(side + "Foot")
        toe = c.rig.index(side + "ToeBase")
        heel = c.rig.index(side + "Heel")
        vector = xyz[:, heel] - xyz[:, toe]
        use = c.contacts[side + "ToeBase"] & (vector[:, 1] < -1e-7) & (vector[:, 1] >= -0.001)
        use[:start] = False
        use[stop:] = False
        if not use.any():
            continue
        horizontal = vector[use].copy()
        horizontal[:, 1] = 0
        correction = between(vector[use], horizontal)
        parent = world[use, c.rig.parents[ankle]]
        target = mul(correction, world[use, ankle])
        local[use, ankle] = mul(inv(mul(parent, c.rig.rest[ankle])), target)
        count += int(use.sum())
        peak = max(peak, float(np.rad2deg(angle(correction)).max()))
    if not count:
        return None, None
    return c.edited("level slight heel tilt at planned support", local=local), dict(
        joint_samples=count, peak_deg=peak
    )


def _sole_depth(c, xyz):
    markers = [c.rig.index(k) for s in SUPPORTS for k in (s.marker, *s.sole)]
    return float(max(0, -xyz[:, markers, 1].min()))


def _check_edited_feet(clip):
    """Recheck the whole retimed source, before any blend. Do not shift contact labels."""
    xyz = clip.fk()[0]
    floating = max(
        (
            float(xyz[mask, clip.rig.index(key), 1].max())
            for key, mask in clip.contacts.items()
            if mask.any()
        ),
        default=0.0,
    )
    if floating <= 1e-4:
        return clip, None
    corrected, rotation = _level_heels(clip, 0, len(clip))
    if corrected is None:
        return clip, dict(accepted=False, initial_float_m=floating, rejected=["no_small_tilt"])
    proposal = stabilize(corrected, SUPPORTS, preserve_swing=True)
    changed = proposal.fk()[0]
    before, after = quality(clip), quality(proposal)
    distance = float(norm(changed - xyz).max())
    reasons = []
    if distance > 0.001:
        reasons.append("edit_over_1mm")
    if any(not np.array_equal(clip.contacts[k], proposal.contacts[k]) for k in clip.contacts):
        reasons.append("changed_support")
    if after["float_max_m"] is None or after["float_max_m"] > 1e-4:
        reasons.append("support_float")
    if after["slide_mean_m_s"] is None or after["slide_mean_m_s"] > 1e-5:
        reasons.append("support_slip")
    if _sole_depth(proposal, changed) > 1e-4:
        reasons.append("sole_penetration")
    for key in ("angle_step_max_deg", "angular_accel_peak_deg_s2", "root_accel_peak_m_s2"):
        if after[key] > 1.05 * before[key] + 1e-7:
            reasons.append(key)
    if (
        norm(np.diff(changed, n=2, axis=0)).max()
        > 1.05 * norm(np.diff(xyz, n=2, axis=0)).max() + 1e-9
    ):
        reasons.append("velocity_change")
    return (clip if reasons else proposal), dict(
        accepted=not reasons,
        rejected=reasons,
        initial_float_m=floating,
        proposed_float_m=after["float_max_m"],
        max_edit_m=distance,
        heel_level=rotation,
    )


def _options(prefix, a, b, sizes, stills, hold):
    yaw = _heading(prefix)
    limits = source_peaks(a, b)
    records = []
    chosen, best, best_score = 0, None, None
    methods = ("position", "velocity") if len(sizes) > 1 else ("position",)
    for method, n in ((m, n) for m in methods for n in sizes):
        # A hold ends precisely at the first frame of the blend. Its duration
        # therefore does not shrink when different overlap lengths are tried.
        left = _append_still(prefix, hold + n - 1) if hold else prefix
        start, stop = len(left) - n, len(left)
        raw = join(left, b, n / prefix.fps, yaw=yaw, travel=method)
        variants = [(raw, None)]
        if len(sizes) > 1:
            leveled, tilt = _level_heels(raw, start, stop)
            if leveled is not None:
                variants.append((leveled, tilt))
        for clip, tilt in variants:
            out = stabilize(clip, SUPPORTS, window=(start, stop))
            out = _lock_stills(out, stills)
            result = assess_join(out, start, stop, supports=SUPPORTS)
            warnings = transition_warnings(result, limits)
            gaps = short_swings(out, start, stop)
            if gaps:
                warnings.append("short_swing")
            reasons = rejection_reasons(records[0]["metrics"], result) + warnings if records else []
            local = result["local"]
            floating = local["float_max_m"] is not None and local["float_max_m"] > 1e-4
            if (
                floating
                and records
                and (records[0]["metrics"]["local"]["float_max_m"] or 0) <= 1e-4
            ):
                reasons.append("new_support_float")
            score = (floating, round(local["velocity_change_max_m_s"], 9), tilt is not None)
            if not reasons and (best_score is None or score < best_score):
                chosen, best, best_score = len(records), out, score
            records.append(
                dict(
                    overlap_frames=n,
                    travel=method,
                    heel_level=tilt,
                    metrics=result,
                    short_swings=gaps,
                    warnings=warnings,
                    rejected=reasons,
                )
            )
    return best, dict(
        yaw_rad=yaw, source_peaks=limits, selected=chosen, changed=bool(chosen), trials=records
    )


def _assemble(plan, clips, *, max_step_deg=None):
    fps = plan["fps"]
    steps = plan["steps"]
    stills, decisions = [], []
    segments = [dict(action=steps[0]["action"], start=0, stop=len(clips[0]))]
    out = clips[0]
    for i, other in enumerate(clips[1:]):
        hold = round(fps * steps[i]["hold_s"])
        if hold:
            stills.append((len(out) - 1, len(out) - 1 + hold))
        sizes = _sizes(clips[i], other, fps, plan["overlap_s"])
        out, record = _options(out, clips[i], other, sizes, stills, hold)
        decisions.append(record)
        segments.append(
            dict(action=steps[i + 1]["action"], start=len(out) - len(other), stop=len(out))
        )
    hold = round(fps * steps[-1]["hold_s"])
    if hold:
        stills.append((len(out) - 1, len(out) - 1 + hold))
        out = _append_still(out, hold)

    warnings = []
    for i, record in enumerate(decisions):
        first = record["trials"][record["selected"]]["metrics"]["local"]
        final = transition(out, first["start"], first["stop"])
        record["final"] = final
        problems = transition_warnings({"local": final}, record["source_peaks"])
        if short_swings(out, first["start"], first["stop"]):
            problems.append("short_swing")
        if not final["support_pairs"]:
            problems.append("no_support_pairs")
        elif final["slide_mean_m_s"] > 1e-5:
            problems.append("support_slip")
        if final["float_max_m"] is not None and final["float_max_m"] > 1e-4:
            problems.append("support_float")
        record["final_warnings"] = problems
        warnings.extend(f"join {i + 1}: {warning}" for warning in problems)
    xyz = out.fk()[0]
    pauses = []
    for first, last in stills:
        drift = float(norm(xyz[first : last + 1] - xyz[first]).max())
        if drift > 1e-9 or not all(v[first : last + 1].all() for v in out.contacts.values()):
            raise ValueError("failed to retain the requested still and both support masks")
        pauses.append(
            dict(start=first, stop=last + 1, seconds=(last - first) / fps, max_drift_m=drift)
        )

    penetration = _sole_depth(out, xyz)
    if penetration > 1e-4:
        warnings.append("sole_penetration")
    if any(step["action"] == "carry" for step in steps) and len(steps) > 1:
        warnings.append("no_prop_constraint_across_actions")
    measurements = quality(out)
    if measurements["slide_mean_m_s"] is not None and measurements["slide_mean_m_s"] > 1e-5:
        warnings.append("support_slip")
    floating = measurements["float_max_m"]
    if (
        floating is not None
        and floating > 1e-4
        and not any("support_float" in record["final_warnings"] for record in decisions)
    ):
        warnings.append("support_float")
    gaps = short_swings(out, 0, len(out))
    if gaps and not any("short_swing" in record["final_warnings"] for record in decisions):
        warnings.append("short_swing")
    if max_step_deg is not None and measurements["angle_step_max_deg"] > max_step_deg:
        warnings.append("angle_step_max_deg")
    summary = dict(
        plan=plan,
        segments=segments,
        stills=pauses,
        joins=[
            dict(
                start=d["final"]["start"],
                stop=d["final"]["stop"],
                yaw_rad=d["yaw_rad"],
                travel=d["trials"][d["selected"]]["travel"],
                heel_level=d["trials"][d["selected"]]["heel_level"],
            )
            for d in decisions
        ],
        warnings=warnings,
    )
    if max_step_deg is not None:
        summary["max_step_deg"] = max_step_deg
    out = out.edited(
        "assemble motion plan",
        meta={
            **out.meta,
            "sequence": summary,
            "contacts": "authored support masks, nearest blend contributor",
        },
    )
    audit = dict(
        version="motion-forge-audit/1",
        **summary,
        decisions=decisions,
        quality=measurements,
        short_swings=gaps,
        sole_penetration_max_m=penetration,
    )
    return out, audit


def compose(plan, *, max_step_deg=None):
    """Return the authored clip and an audit. Nothing is downloaded or written."""
    plan = validate(plan)
    if max_step_deg is not None and (
        type(max_step_deg) not in (int, float) or not 0 < max_step_deg <= 180
    ):
        raise ValueError("max_step_deg must be in (0, 180]")
    clips, checks = [], []
    for i, step in enumerate(plan["steps"], 1):
        clip = _author(step, plan["fps"])
        if step["speed"] != 1 or step["stride"] != 1:
            clip, check = _check_edited_feet(clip)
            if check:
                checks.append(dict(step=i, **check))
        clips.append(clip)
    result, audit = _assemble(plan, clips, max_step_deg=max_step_deg)
    audit["edited_supports"] = checks
    return result, audit
