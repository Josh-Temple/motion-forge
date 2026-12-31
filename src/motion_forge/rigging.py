"""Rig-neutral normalization, reflection and rest-space orientation transfer."""

from dataclasses import replace

import numpy as np

from .model import Clip
from .rotation import axis_angle, identity, inv, mul, rotate


def place(clip, yaw=0.0, origin=(0, 0), scale=1.0):
    """Set initial XZ, turn by radians around +Y and scale the entire rig about the floor."""
    if not 0 < scale < np.inf:
        raise ValueError("scale must be positive")
    rig = replace(clip.rig, offsets=clip.rig.offsets * scale)
    turn = axis_angle([0, 1, 0], yaw)
    local = clip.local.copy()
    local[:, 0] = mul(inv(rig.rest[0]), mul(turn, mul(rig.rest[0], local[:, 0])))
    t = clip.translations * scale
    root = clip.root.copy()
    root[:, [0, 2]] -= root[0, [0, 2]]
    t[:, 0] = rotate(turn, root) * scale - rig.offsets[0]
    t[:, 0, [0, 2]] += origin
    return clip.edited(
        f"place yaw={yaw} origin={origin} scale={scale}", rig=rig, local=local, translations=t
    )


def normalize(clip, chain, length=1.0, forward=(0, 0, 1)):
    """Scale an explicit rest chain to length, align horizontal forward and centre."""
    ids = [clip.rig.index(k) for k in chain]
    if len(ids) < 2 or any(
        clip.rig.parents[j] != i for i, j in zip(ids[:-1], ids[1:], strict=True)
    ):
        raise ValueError("expected a connected chain")
    distance = np.linalg.norm(clip.rig.offsets[ids[1:]], axis=-1).sum()
    if distance <= 1e-10 or np.hypot(forward[0], forward[2]) < 1e-10:
        raise ValueError("undefined normalization reference")
    return place(clip, -np.arctan2(forward[0], forward[2]), scale=length / distance)


def retarget(clip, target, mapping, *, scale=1.0):
    """Transfer world-space rest deltas. Mapping is source name -> target name.

    Unmapped targets follow the animated parent in their own rest frame.
    Preserves target offsets. Only root translation transfers.
    """
    src = clip.rig
    if (
        mapping.get(src.names[0]) != target.names[0]
        or len(set(mapping.values())) != len(mapping)
        or not 0 < scale < np.inf
    ):
        raise ValueError("map root to root, one-to-one, with positive scale")
    ids = {}
    for k, v in mapping.items():
        i, j = src.index(k), target.index(v)
        # End-site correspondences transfer masks, never a joint orientation.
        if k not in src.ends and v not in target.ends:
            ids[j] = i
    rest_src = Clip.still(src).fk()[1][0]
    rest_target = Clip.still(target).fk()[1][0]
    animated = clip.fk()[1]
    local = identity(len(clip), len(target))
    world = local.copy()
    for j, p in enumerate(target.parents):
        base = mul(world[:, p], target.rest[j]) if p >= 0 else target.rest[j]
        if j in ids:
            i = ids[j]
            desired = mul(mul(animated[:, i], inv(rest_src[i])), rest_target[j])
            local[:, j] = mul(inv(base), desired)
        world[:, j] = mul(base, local[:, j])
    t = np.zeros((len(clip), len(target), 3))
    t[:, 0] = scale * clip.translations[:, 0]
    contacts = {mapping[k]: v.copy() for k, v in clip.contacts.items() if k in mapping}
    return clip.edited(
        f"retarget scale={scale} map={mapping}",
        rig=target,
        translations=t,
        local=local,
        contacts=contacts,
    )


def mirror(clip, pairs=()):
    """Reflect across x=0 and optionally swap all bilateral labels, including ends."""
    r = clip.rig
    perm = list(range(len(r)))
    for a, b in pairs:
        i, j = r.index(a), r.index(b)
        if i == j or perm[i] != i or perm[j] != j:
            raise ValueError("reflection pairs must be disjoint")
        perm[i], perm[j] = j, i
    if perm[0] != 0 or any(r.parents[perm[j]] != perm[r.parents[j]] for j in range(1, len(r))):
        raise ValueError("pairs do not preserve topology")
    if {r.names[perm[r.index(k)]] for k in r.ends} != set(r.ends):
        raise ValueError("pairs must map end sites to end sites")
    sign = [1, -1, -1, 1]
    rig = replace(r, offsets=r.offsets[perm] * [-1, 1, 1], rest=r.rest[perm] * sign)
    return clip.edited(
        "mirror X",
        rig=rig,
        local=clip.local[:, perm] * sign,
        translations=clip.translations[:, perm] * [-1, 1, 1],
        contacts={r.names[perm[r.index(k)]]: v.copy() for k, v in clip.contacts.items()},
    )
