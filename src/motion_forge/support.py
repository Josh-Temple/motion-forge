"""Multi-leg contact editing for floor supports on independent two-link chains."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import diags, eye
from scipy.sparse.linalg import spsolve

from .kinematics import Limb, runs, solve_two_bone
from .model import Clip
from .rotation import unit


@dataclass(frozen=True)
class Support:
    """Lock marker in XZ. Optional sole points enforce clearance without changing tip rotation."""

    limb: Limb
    marker: str
    sole: tuple[str, ...] = ()


def _path(points, mask, floor, scale, preserve_swing=False):
    """Least squares proximity + curvature, eliminating equality constraints at anchors."""
    n = len(points)
    out = points.copy()
    for lo, hi in runs(mask):
        out[lo:hi] = np.median(points[lo:hi], axis=0)
        out[lo:hi, 1] = floor
    free = ~mask
    if n > 2 and free.any() and mask.any() and scale:
        d2 = diags([1.0, -2.0, 1.0], [0, 1, 2], shape=(n - 2, n))
        h = (eye(n) + scale**4 * (d2.T @ d2)).tocsr()[free]
        # Penalize curvature of either the final path or only its displacement.
        reference = points if preserve_swing else np.zeros_like(points)
        rhs = (points - reference)[free] - h[:, mask] @ (out - reference)[mask]
        out[free] = reference[free] + spsolve(h[:, free].tocsc(), rhs)
    return out


def _envelope(drop, width):
    """Smooth one-sided upper envelope of required downward root displacements."""
    if not width:
        return drop
    radius = min(len(drop) - 1, int(np.ceil(width * 4)))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / width) ** 2)
    out = np.zeros_like(drop)
    for j in np.argsort(-drop):
        if drop[j] > out[j]:
            lo, hi = max(0, j - radius), min(len(drop), j + radius + 1)
            out[lo:hi] += (drop[j] - out[j]) * kernel[lo - j + radius : hi - j + radius]
    return out


def _ancestors(rig, j):
    while j >= 0:
        yield j
        j = rig.parents[j]


def _weights(mask, window, scale, delta):
    """Include whole intersecting stances, fading only through the adjacent swings."""
    if window is None:
        return np.ones(len(mask))
    lo, hi = window
    if not (0 <= lo < hi <= len(mask)) or not isinstance(lo, int) or not isinstance(hi, int):
        raise ValueError("expected half-open frame range within the clip")
    contact = runs(mask)
    for start, stop in contact:
        if start < hi and stop > lo:
            lo, hi = min(lo, start), max(hi, stop)
    # An extended stance can continue well beyond a join. An unchanged far
    # endpoint needs no ramp into the unrelated swing (e.g. the next jump).
    if lo < window[0] and np.linalg.norm(delta[lo]) < 1e-9:
        changed = np.flatnonzero(np.linalg.norm(delta[lo : window[0]], axis=1) >= 1e-9)
        lo = lo + int(changed[0]) if len(changed) else window[0]
    if hi > window[1] and np.linalg.norm(delta[hi - 1]) < 1e-9:
        changed = np.flatnonzero(np.linalg.norm(delta[window[1] : hi], axis=1) >= 1e-9)
        hi = window[1] + int(changed[-1]) + 1 if len(changed) else window[1]
    before = max((b for a, b in contact if b <= lo), default=-len(mask))
    after = min((a for a, b in contact if a >= hi), default=2 * len(mask))
    width = max(1, round(4 * scale))
    k = np.arange(len(mask))
    x = np.maximum(
        (lo - k) / min(width, lo - before + 1), (k - hi + 1) / min(width, after - hi + 1)
    )
    return 0.5 * (1.0 + np.cos(np.pi * np.clip(x, 0, 1)))


def stabilize(
    clip: Clip,
    supports,
    *,
    floor=0.0,
    smoothing=0.045,
    reserve=10.0,
    max_drop=0.1,
    window=None,
    preserve_swing=False,
):
    """Plan swing paths, lower a shared root where needed, then solve all legs.

    smoothing is a characteristic time in seconds. reserve is the requested knee
    flexion margin in degrees. max_drop limits vertical root adjustment (metres).
    preserve_swing regularizes the change to the swing path instead of its absolute curvature.
    A half-open frame window limits editing to the chosen transition, intersecting
    stances and neighbouring fades, including root adjustment on adjacent frames.
    No horizontal root motion or bone lengths are changed. If orientation and
    sole clearance conflict, clearance wins. Inspect residuals for unreachable
    targets and marker lift. Not suitable for ladders, stairs or non-floor grips.
    """
    supports = tuple(supports)
    params = (floor, smoothing, reserve, max_drop)
    if (
        not supports
        or not np.all(np.isfinite(params))
        or min(smoothing, max_drop) < 0
        or not 0 <= reserve < 90
    ):
        raise ValueError("expected supports and finite floor, smoothing, reach and drop settings")
    rig = clip.rig
    p, q = clip.fk()
    targets = []
    bases = set()
    drop = np.zeros(len(clip))
    scale = smoothing * clip.fps
    for spec in supports:
        limb = spec.limb
        a, b, tip = limb.indices(rig)
        if a in bases or not a:
            raise ValueError("each limb needs an independent non-root base")
        bases.add(a)
        ids = [rig.index(k) for k in (spec.marker, *spec.sole)]
        if any(tip not in _ancestors(rig, j) for j in ids) or spec.marker not in clip.contacts:
            raise ValueError("marker needs a mask and all sole points must belong to the tip")
        i = ids[0]
        marker = _path(p[:, i], clip.contacts[spec.marker], floor, scale, preserve_swing)
        lower = floor + p[:, i, 1] - np.min(p[:, ids, 1], axis=1)
        marker[:, 1] = np.maximum(marker[:, 1], lower)
        weight = _weights(clip.contacts[spec.marker], window, scale, marker - p[:, i])
        target = p[:, tip] + weight[:, None] * (marker - p[:, i])
        thigh, shin = p[:, b] - p[:, a], p[:, tip] - p[:, b]
        chord = unit(thigh + shin, unit(limb.pole))
        pole = unit(thigh - chord * (thigh * chord).sum(-1, keepdims=True), unit(limb.pole))
        u, v = (np.linalg.norm(x, axis=-1) for x in (thigh, shin))
        reach2 = u * u + v * v + 2 * u * v * np.cos(np.deg2rad(reserve * weight))
        delta = p[:, a] - target
        dy = np.sqrt(np.maximum(0, reach2 - delta[:, 0] ** 2 - delta[:, 2] ** 2))
        drop = np.maximum(drop, np.where(weight > 0, delta[:, 1] - dy, 0))
        targets.append((limb, target, pole, None if limb.tip in rig.ends else q[:, tip], weight))

    if any(bases.intersection(_ancestors(rig, rig.parents[a])) for a in bases):
        raise ValueError("support limbs must be on independent branches")
    adjusted = clip.translations.copy()
    shift = np.minimum(max_drop, _envelope(drop, 1.6 * scale))
    adjusted[:, 0, 1] -= shift
    out = clip.edited("joint reach envelope", translations=adjusted)
    for limb, target, pole, tip_world, weight in targets:
        result = solve_two_bone(out, limb, target, pole=pole, tip_world=tip_world)
        unchanged = (weight == 0) & (shift == 0)
        result.local[unchanged] = out.local[unchanged]
        out = result
    return out.edited(
        f"stabilize {supports} floor={floor} smoothing={smoothing} "
        f"reserve={reserve} max_drop={max_drop} window={window} preserve_swing={preserve_swing}"
    )
