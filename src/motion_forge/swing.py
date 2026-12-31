"""Local leg rotation editing. Supplied stance frames remain fixed."""

import numpy as np
from scipy.sparse import diags, eye
from scipy.sparse.linalg import spsolve

from .rotation import unit


def _filter(q, free, scale):
    """Solve quadratic curvature regularization, then project back to unit S³.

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
    d2 = diags([1.0, -2.0, 1.0], [0, 1, 2], shape=(n - 2, n))
    h = (eye(n) + scale**4 * (d2.T @ d2)).tocsr()[free]
    rhs = x[free] - h[:, ~free] @ x[~free]
    solved = spsolve(h[:, free].tocsc(), rhs).reshape(-1, q.shape[1], 4)
    result = q.copy()
    result[free] = unit(solved) * signs[free]
    return result


def _candidate(clip, supports, seconds, *, lock=True):
    local = clip.local.copy()
    for spec in supports:
        ids = spec.limb.indices(clip.rig)
        free = ~clip.contacts[spec.marker] if lock else np.ones(len(clip), bool)
        local[:, ids] = _filter(clip.local[:, ids], free, seconds * clip.fps)
    return clip.edited(f"swing smoothing {seconds}s stance_lock={lock}", local=local)
