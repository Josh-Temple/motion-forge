"""Convert sampled MuJoCo floating-base hinge poses into rig-independent clips."""

import numpy as np

from .model import Clip, Rig
from .rotation import axis_angle, identity, inv, mul

# X forward, Y left, Z up -> X left, Y up, Z forward. Proper rotation.
XYZ = [1, 2, 0]
WXYZ = [2, 3, 1, 0]


def hinge_clip(model, qpos, *, fps, sites=(), contacts=None, sources=None, scale=1.0):
    """Import absolute free-root + scalar hinge qpos on one connected body tree.

    Non-root bodies may be fixed or have ordered hinges through their origins.
    scale specifies metres per native model unit.
    Optional site centres are fixed landmarks. Native angular limits are checked,
    never clipped. Only the resulting kinematic pose is represented, not controls.
    """
    from mujoco import mjtJoint

    if not 0 < scale < np.inf:
        raise ValueError("scale must be positive and finite")
    frames = np.asarray(qpos, dtype=float)
    if (
        frames.ndim != 2
        or frames.shape[1] != model.nq
        or not len(frames)
        or not np.all(np.isfinite(frames))
    ):
        raise ValueError("expected finite qpos of shape (frames, model.nq)")
    if (
        model.nbody < 2
        or model.body_jntnum[1] != 1
        or model.jnt_type[0] != mjtJoint.mjJNT_FREE
        or np.any(model.body_parentid[2:] == 0)
    ):
        raise ValueError("expected a single free root")
    names = [model.body(k).name for k in range(1, model.nbody)]
    parents = (model.body_parentid[1:] - 1).tolist()
    rest = list(model.body_quat[1:][:, WXYZ])
    offset = list(model.body_pos[1:][:, XYZ])
    sites = tuple(sites)
    for name in sites:
        site = model.site(name)
        body = int(model.site_bodyid[site.id])
        if body == 0:
            raise ValueError("a world site is not part of the articulated tree")
        names.append(name)
        parents.append(body - 1)
        rest.append(identity())
        offset.append(model.site_pos[site.id, XYZ])
    rig = Rig(names, parents, np.asarray(offset) * scale, rest, ends=sites)
    translations = np.zeros((len(frames), len(rig), 3))
    translations[:, 0] = frames[:, XYZ] * scale - rig.offsets[0]
    local = identity(len(frames), len(rig))
    local[:, 0] = mul(inv(rig.rest[0]), frames[:, 3:7][:, WXYZ])
    hinges = {}
    for body in range(2, model.nbody):
        if not model.body_jntnum[body]:
            continue
        first = model.body_jntadr[body]
        for j in range(first, first + model.body_jntnum[body]):
            if model.jnt_type[j] != mjtJoint.mjJNT_HINGE or np.any(model.jnt_pos[j]):
                raise ValueError("expected centred hinges on each moving link")
            i = model.jnt_qposadr[j]
            axis = model.jnt_axis[j, XYZ]
            delta = frames[:, i] - model.qpos0[i]
            bounds = None
            if model.jnt_limited[j]:
                bounds = model.jnt_range[j] - model.qpos0[i]
                if np.any((delta < bounds[0] - 1e-9) | (delta > bounds[1] + 1e-9)):
                    raise ValueError(f"pose outside angle limits of {names[body - 1]}")
                bounds = bounds.tolist()
            local[:, body - 1] = mul(local[:, body - 1], axis_angle(axis, delta))
            hinges.setdefault(names[body - 1], []).append(
                dict(name=model.joint(j).name, axis=axis.tolist(), relative_range_rad=bounds)
            )
    return Clip(
        rig,
        fps,
        local,
        translations,
        contacts=contacts or {},
        sources=sources or [],
        meta=dict(
            hinges=hinges, metres_per_unit=scale, contacts="supplied" if contacts else "unknown"
        ),
    )
