"""Broadcasting active rotations; mul(a,b) applies b first."""

import numpy as np
from scipy.spatial.transform import Rotation

EPS = 1e-10


def unit(x, fallback=None):
    x = np.asarray(x, dtype=float)
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    if fallback is None:
        if np.any(n < EPS):
            raise ValueError("undefined direction")
        return x / n
    return np.where(n < EPS, fallback, x / np.maximum(n, EPS))


def identity(*shape):
    q = np.zeros((*shape, 4))
    q[..., 3] = 1
    return q


def inv(q):
    return np.asarray(q) * [-1, -1, -1, 1]


def mul(a, b):
    a, b = np.asarray(a), np.asarray(b)
    v, w = a[..., :3], a[..., 3:]
    u, s = b[..., :3], b[..., 3:]
    return np.concatenate(
        [w * u + s * v + np.cross(v, u), w * s - (v * u).sum(-1, keepdims=True)], -1
    )


def rotate(q, v):
    a = np.asarray(q)[..., :3]
    t = 2 * np.cross(a, v)
    return v + np.asarray(q)[..., 3:] * t + np.cross(a, t)


def axis_angle(axis, radians):
    theta = np.asarray(radians)[..., None] * 0.5
    xyz = unit(axis) * np.sin(theta)
    return np.concatenate([xyz, np.broadcast_to(np.cos(theta), xyz.shape[:-1] + (1,))], -1)


def between(a, b):
    """Shortest arc, deterministic orthogonal axis for antiparallel vectors."""
    a, b = np.broadcast_arrays(unit(a), unit(b))
    cross = np.cross(a, b)
    w = 1 + np.sum(a * b, axis=-1, keepdims=True)
    axis = unit(np.cross(a, np.eye(3)[np.argmin(abs(a), axis=-1)]))
    return unit(np.concatenate([np.where(w < EPS, axis, cross), np.where(w < EPS, 0, w)], -1))


def angle(q):
    return 2 * np.arctan2(np.linalg.norm(q[..., :3], axis=-1), abs(q[..., 3]))


def mix(a, b, weight):
    """Shortest-path SLERP. weight broadcasts against the leading dimensions."""
    a, b = np.asarray(a), np.asarray(b)
    dot = np.sum(a * b, axis=-1, keepdims=True)
    b = np.where(dot < 0, -b, b)
    theta = np.arccos(np.clip(abs(dot), 0, 1))
    w = np.asarray(weight)[..., None]
    # sinc keeps the limit at zero angle well-defined.
    return unit((1 - w) * np.sinc((1 - w) * theta / np.pi) * a + w * np.sinc(w * theta / np.pi) * b)


def matrices(q):
    return Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(*q.shape[:-1], 3, 3)
