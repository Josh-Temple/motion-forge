"""Batched inverse kinematics, articulated constraints and contact editing."""

from dataclasses import dataclass

import numpy as np

from .model import Clip
from .rotation import EPS, angle, axis_angle, between, identity, inv, mix, mul, rotate, unit


@dataclass(frozen=True)
class Limb:
    """Three consecutive joints and a world-space bend direction (not a point)."""

    base: str
    middle: str
    tip: str
    pole: tuple[float, float, float] = (0, 0, 1)

    def indices(self, rig):
        a, b, c = (rig.index(k) for k in (self.base, self.middle, self.tip))
        if rig.parents[c] != b or rig.parents[b] != a:
            raise ValueError("two-bone IK needs three consecutive joints")
        return a, b, c


def _local(rig, j, parent_q, world_q):
    return mul(inv(mul(parent_q, rig.rest[j])), world_q)


def _parent(q, rig, j):
    return q[:, rig.parents[j]] if j else identity(len(q))


def solve_two_bone(clip: Clip, limb: Limb, target, *, pole=None, flex=(0, 180), tip_world=None):
    """Set the tip position in world space. Unreachable targets saturate without scaling.

    flex is a pair in degrees (zero is straight). A supplied tip_world rotation
    stabilizes an ankle/wrist. Current twist is transported by a shortest arc.
    """
    a, b, c = limb.indices(clip.rig)
    if not 0 <= flex[0] <= flex[1] <= 180:
        raise ValueError("flex must be within [0,180]")
    xyz, q = clip.fk()
    ab = xyz[:, b] - xyz[:, a]
    bc = xyz[:, c] - xyz[:, b]
    u, v = (np.linalg.norm(d, axis=-1, keepdims=True) for d in (ab, bc))
    if np.any(np.minimum(u, v) < EPS):
        raise ValueError("zero-length IK segment")
    chord = target - xyz[:, a]
    direction = unit(chord, unit(ab))
    bend = unit(limb.pole if pole is None else pole)
    perpendicular = bend - direction * (bend * direction).sum(-1, keepdims=True)
    alt = np.eye(3)[np.argmin(abs(direction), axis=-1)]
    normal = unit(perpendicular, unit(np.cross(direction, alt)))
    near, far = (
        np.sqrt(np.maximum(0, u * u + v * v + 2 * u * v * np.cos(np.deg2rad(d))))
        for d in reversed(flex)
    )
    distance = np.clip(np.linalg.norm(chord, axis=-1, keepdims=True), near, far)
    # Equal lengths can fold completely. In that limit the elbow lies on the pole.
    along = (distance * distance + u * u - v * v) / (2 * np.maximum(distance, EPS))
    along = np.where(distance < EPS, 0, along)
    height = np.sqrt(np.maximum(u * u - along * along, 0))
    first = along * direction + height * normal
    second = distance * direction - first
    swing = between(ab, first)
    qa = mul(swing, q[:, a])
    qb = mul(between(rotate(swing, bc), second), mul(swing, q[:, b]))
    out = clip.local.copy()
    out[:, a] = _local(clip.rig, a, _parent(q, clip.rig, a), qa)
    out[:, b] = _local(clip.rig, b, qa, qb)
    if tip_world is not None:
        if limb.tip in clip.rig.ends:
            raise ValueError("a fixed end site cannot be oriented")
        out[:, c] = _local(clip.rig, c, qb, tip_world)
    return clip.edited(f"ik {limb.tip} flex={flex}", local=out)


def aim(clip, joint, target, *, axis=(0, 0, 1), weight=1.0, max_degrees=180.0):
    """World-space look/reach with angular cap relative to the current direction."""
    if not 0 <= max_degrees <= 180 or not np.all(
        (0 <= np.asarray(weight)) & (np.asarray(weight) <= 1)
    ):
        raise ValueError("invalid aim angle or weight")
    pos, q = clip.fk()
    j = clip.rig.index(joint)
    delta = between(rotate(q[:, j], axis), target - pos[:, j])
    factor = np.minimum(1, np.deg2rad(max_degrees) / np.maximum(angle(delta), EPS)) * weight
    world = mul(mix(identity(), delta, factor), q[:, j])
    local = clip.local.copy()
    local[:, j] = _local(clip.rig, j, _parent(q, clip.rig, j), world)
    return clip.edited(f"aim {joint}", local=local)


def limit(clip, joint, axis, *, swing=180, twist=(-180, 180)):
    """Clamp swing cone and signed twist of a joint in its rest frame (degrees)."""
    if not 0 <= swing <= 180 or not -180 <= twist[0] <= twist[1] <= 180:
        raise ValueError("invalid swing/twist limits")
    out = clip.local.copy()
    j = clip.rig.index(joint)
    a = unit(axis)
    q = out[:, j]
    q = np.where(q[:, 3:] < 0, -q, q)
    w = q[:, 3]
    d = q[:, :3] @ a
    theta = 2 * np.arctan2(d, w)
    theta = np.where(np.hypot(d, w) < EPS, 0, theta)
    bend = mul(q, inv(axis_angle(a, theta)))
    amount = np.minimum(1, np.deg2rad(swing) / np.maximum(angle(bend), EPS))
    out[:, j] = mul(
        mix(identity(), bend, amount), axis_angle(a, np.clip(theta, *np.deg2rad(twist)))
    )
    return clip.edited(f"limit {joint} swing={swing} twist={twist}", local=out)


def runs(mask):
    """Contiguous true intervals as half-open indices."""
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(int)))
    return edges.reshape(-1, 2)


def plant(clip, limb, *, marker=None, floor=0.0, fade=0.08, pole=None):
    """Lock a tip or one of its descendants; ramp the correction across swing frames.

    floor=None preserves median contact height. A planted marker with varying foot
    orientation does not constrain the entire sole. Inspect residuals for saturation.
    """
    marker = marker or limb.tip
    i = clip.rig.index(marker)
    _, _, tip = limb.indices(clip.rig)
    ancestor = i
    while ancestor not in (-1, tip):
        ancestor = clip.rig.parents[ancestor]
    if ancestor != tip or marker not in clip.contacts or fade < 0:
        raise ValueError("plant needs a tip/descendant mask and nonnegative fade")
    mask = clip.contacts[marker]
    if not mask.any():
        return clip.edited(f"plant {marker} no contacts")
    p, q = clip.fk()
    correction = np.zeros_like(p[:, i])
    for lo, hi in runs(mask):
        samples = p[lo:hi, i]
        goal = np.median(samples, axis=0)
        if floor is not None:
            goal[1] = floor
        correction[lo:hi] = goal - samples
    width = round(clip.fps * fade)
    if width:
        for lo, hi in runs(~mask):
            # Smooth between the two corrections if the swing is very short.
            left = correction[lo - 1] if lo else np.zeros(3)
            right = correction[hi] if hi < len(clip) else np.zeros(3)
            n = hi - lo
            d = np.arange(1, n + 1)[:, None]
            span = min(width + 1, n + 1)

            def fall(x, span=span):
                return 0.5 + 0.5 * np.cos(np.pi * np.minimum(1, x / span))

            correction[lo:hi] = fall(d) * left + fall(n + 1 - d) * right
    if pole is None:
        a, b, _ = limb.indices(clip.rig)
        chord = unit(p[:, tip] - p[:, a], unit(limb.pole))
        ab = p[:, b] - p[:, a]
        pole = unit(ab - chord * (ab * chord).sum(-1, keepdims=True), unit(limb.pole))
    result = solve_two_bone(
        clip,
        limb,
        p[:, tip] + correction,
        pole=pole,
        tip_world=None if limb.tip in clip.rig.ends else q[:, tip],
    )
    untouched = np.linalg.norm(correction, axis=-1) < EPS
    result.local[untouched] = clip.local[untouched]
    return result.edited(f"plant {marker} floor={floor} fade={fade}")
