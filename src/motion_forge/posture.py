"""Add a bounded, temporary rotation around a joint's own axis."""

from numbers import Integral, Real

import numpy as np

from .rotation import axis_angle, mul


def weights(start, peak, stop, curve="quintic"):
    """Angular weight on [start, stop). The first and last samples are unchanged."""
    if not all(isinstance(k, Integral) and not isinstance(k, bool) for k in (start, peak, stop)):
        raise ValueError("rotation frames must be integers")
    if not 0 <= start < peak < stop - 1:
        raise ValueError("expected start < peak < stop-1, including both zero-weight samples")
    u = np.r_[np.linspace(0, 1, peak - start + 1), np.linspace(1, 0, stop - peak)[1:]]
    if curve == "linear":
        return u
    if curve == "cosine":
        return (1 - np.cos(u * np.pi)) / 2
    if curve != "quintic":
        raise ValueError("expected quintic, cosine or linear timing")
    return u**3 * (10 + u * (-15 + u * 6))


def supported_descendant(clip, joint, start, stop):
    """First potentially affected support. A point's own rotation cannot move that point."""
    r = clip.rig
    index = r.index(joint)
    for name, mask in clip.contacts.items():
        p = r.parents[r.index(name)]
        while p >= 0:
            if p == index:
                if mask[start + 1 : stop - 1].any():
                    return name
                break
            p = r.parents[p]
    return None


def rotate_window(clip, joint, axis, degrees, start, peak, stop, *, curve="quintic"):
    """Postmultiply a local rotation, preserving the rest pose and all other channels.

    Frame indices address the input clip, before cropping, retiming or mirroring.
    Known floor supports below this joint are protected on nonzero-weight frames.
    No joint limits or missing contact labels are inferred.
    """
    if joint not in clip.rig.names or joint in clip.rig.ends:
        raise ValueError(f"expected an animated joint, got {joint!r}")
    if not isinstance(axis, str) or axis not in ("X", "Y", "Z"):
        raise ValueError("expected local rotation axis X, Y or Z")
    if isinstance(degrees, bool) or not isinstance(degrees, Real) or not -180 <= degrees <= 180:
        raise ValueError("rotation must be finite and within +/-180 degrees")
    if not isinstance(stop, Integral) or stop > len(clip):
        raise ValueError("rotation window extends beyond the clip")
    amount = weights(start, peak, stop, curve) * float(degrees)
    protected = supported_descendant(clip, joint, start, stop)
    if protected and degrees:
        raise ValueError(f"rotation of {joint!r} would affect support {protected!r}")
    k = clip.rig.index(joint)
    local = clip.local.copy()
    v = np.eye(3)["XYZ".index(axis)]
    local[start:stop, k] = mul(local[start:stop, k], axis_angle(v, np.radians(amount)))
    operation = dict(
        operation="rotate_window",
        joint=joint,
        axis=axis,
        degrees=float(degrees),
        start=int(start),
        peak=int(peak),
        stop=int(stop),
        curve=curve,
    )
    return clip.edited(operation, local=local)
