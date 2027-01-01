"""Time, stride, transitions and locomotion cycles."""

import numpy as np

from .model import Clip
from .rigging import place
from .rotation import mix


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def sample(clip, times, fps):
    """Resample source seconds in order (or in reverse), with nearest contact masks."""
    times = np.asarray(times, dtype=float)
    if (
        times.ndim != 1
        or not len(times)
        or not np.isfinite(times).all()
        or times.min() < -1e-9
        or times.max() > clip.duration + 1e-9
    ):
        raise ValueError("sample times outside clip")
    index = np.clip(times * clip.fps, 0, len(clip) - 1)
    a = index.astype(int)
    b = np.minimum(a + 1, len(clip) - 1)
    weight = (index - a)[:, None]
    t = clip.translations
    return clip.edited(
        f"sample n={len(times)} fps={fps}",
        fps=fps,
        local=mix(clip.local[a], clip.local[b], weight),
        translations=t[a] + weight[..., None] * (t[b] - t[a]),
        contacts={k: v[np.rint(index).astype(int)] for k, v in clip.contacts.items()},
    )


def retime(clip, speed=1.0, *, fps=None, ramp_in=0.0, ramp_out=0.0, hold=0.0):
    """Change average speed, smoothly accelerate/decelerate, optionally hold the end.

    Ramps are fractions of the new active interval. Integrate a trapezoidal velocity
    profile, then normalize its area so no source frames are lost at the endpoints.
    """
    if not 0 < speed < np.inf or min(ramp_in, ramp_out, hold) < 0 or ramp_in + ramp_out > 1:
        raise ValueError("invalid speed, ramps or hold duration")
    fps = clip.fps if fps is None else fps
    if not 0 < fps < np.inf:
        raise ValueError("invalid fps")
    intervals = max(int(len(clip) > 1), round(clip.duration * fps / speed))
    x = np.linspace(0, 1, intervals + 1)
    area = 1 - 0.5 * (ramp_in + ramp_out)
    integral = x - 0.5 * ramp_in
    if ramp_in:
        integral = np.where(x < ramp_in, 0.5 * x * x / ramp_in, integral)
    if ramp_out:
        integral = np.where(x > 1 - ramp_out, area - 0.5 * (1 - x) ** 2 / ramp_out, integral)
    times = np.pad(
        np.clip(integral / area, 0, 1) * clip.duration, (0, round(hold * fps)), mode="edge"
    )
    return sample(clip, times, fps).edited(f"speed={speed} ramps={ramp_in},{ramp_out} hold={hold}")


def stride(clip, factor):
    """Scale horizontal root travel. Replant annotated feet after large changes."""
    if not 0 < factor < np.inf:
        raise ValueError("invalid stride")
    t = clip.translations.copy()
    t[:, 0, [0, 2]] += (factor - 1) * (clip.root[:, [0, 2]] - clip.root[0, [0, 2]])
    return clip.edited(f"stride={factor}", translations=t)


def _compatible(a, b):
    if (
        a.rig.names != b.rig.names
        or a.rig.parents != b.rig.parents
        or a.rig.ends != b.rig.ends
        or not np.allclose(a.rig.offsets, b.rig.offsets, rtol=0, atol=1e-8)
        or np.any(
            np.minimum(
                np.linalg.norm(a.rig.rest - b.rig.rest, axis=-1),
                np.linalg.norm(a.rig.rest + b.rig.rest, axis=-1),
            )
            > 1e-8
        )
        or not np.isclose(a.fps, b.fps, atol=1e-8, rtol=0)
    ):
        raise ValueError("retarget and resample to matching rigs and fps first")


def blend(a, b, weight):
    """Blend equal-length tracks, preserving only jointly annotated contact keys."""
    _compatible(a, b)
    if len(a) != len(b):
        raise ValueError("blend needs equal sample counts")
    w = np.broadcast_to(weight, (len(a),))
    if not np.all((0 <= w) & (w <= 1)):
        raise ValueError("blend weight outside [0,1]")
    contacts = {
        k: np.where(w < 0.5, a.contacts[k], b.contacts[k]) for k in a.contacts if k in b.contacts
    }
    return a.edited(
        "blend",
        sources=a.sources + b.sources,
        local=mix(a.local, b.local, w[:, None]),
        translations=a.translations + (b.translations - a.translations) * w[:, None, None],
        contacts=contacts,
        meta={
            "history": a.meta.get("history", []),
            "other_history": b.meta.get("history", []),
            "contacts": "nearest blend contributor",
        },
    )


def join(a: Clip, b: Clip, seconds=0.3, *, yaw=0.0, travel="position"):
    """Smooth SLERP with midpoint position registration or blended XZ increments."""
    _compatible(a, b)
    n = round(seconds * a.fps)
    if not 2 <= n <= min(len(a), len(b)):
        raise ValueError("overlap must fit both clips and contain at least two samples")
    b = place(b, yaw)
    anchor = (n - 1) // 2
    delta = a.root[-n + anchor, [0, 2]] - b.root[anchor, [0, 2]]
    b = place(b, origin=delta)
    mid = blend(a.crop(len(a) - n, len(a)), b.crop(0, n), smooth(np.linspace(0, 1, n)))

    def merge(x, y, z):
        return np.concatenate([x[:-n], y, z[n:]])

    translations = merge(a.translations, mid.translations, b.translations)
    if travel == "velocity":
        if n < 3:
            raise ValueError("velocity blending needs three samples")
        # Blend displacements on the shared clock. Unlike a position crossfade,
        # this has no velocity term from changes in the blending weight itself.
        xz = [0, 2]
        da = np.diff(a.root[-n:, xz], axis=0)
        db = np.diff(b.root[:n, xz], axis=0)
        weight = smooth(np.linspace(0, 1, n - 1))[:, None]
        path = a.translations[-n, 0, xz] + np.cumsum(da + (db - da) * weight, axis=0)
        stop = len(a)
        delta = path[-1] - translations[stop - 1, 0, xz]
        translations[stop - n + 1 : stop, 0, xz] = path
        translations[stop:, 0, xz] += delta
    elif travel != "position":
        raise ValueError("travel must be position or velocity")
    return mid.edited(
        f"join overlap={n} yaw={yaw}" + (" velocity" if travel == "velocity" else ""),
        local=merge(a.local, mid.local, b.local),
        translations=translations,
        contacts={k: merge(a.contacts[k], v, b.contacts[k]) for k, v in mid.contacts.items()},
    )


def loop(clip, seconds=0.2):
    """Crossfade tail into the next head. Last sample duplicates first plus travel.

    Use [0:-1] for repetition, adding the returned root displacement each cycle.
    """
    n = round(seconds * clip.fps)
    if n < 2 or 2 * n >= len(clip):
        raise ValueError("loop needs two non-overlapping windows and a body")
    # Keep a complete cycle from start of overlap to start of next overlap.
    travel = clip.root[-n, [0, 2]] - clip.root[0, [0, 2]]
    head = place(clip.crop(0, n), origin=clip.root[0, [0, 2]] + travel)
    mid = blend(clip.crop(len(clip) - n, len(clip)), head, smooth(np.linspace(0, 1, n)))

    def combine(x, y):
        return np.concatenate([x[n - 1 : -n], y])

    return clip.edited(
        f"loop overlap={n}",
        local=combine(clip.local, mid.local),
        translations=combine(clip.translations, mid.translations),
        contacts={k: combine(v, mid.contacts[k]) for k, v in clip.contacts.items()},
    )


def match_overlap(
    a: Clip,
    b: Clip,
    seconds=0.3,
    *,
    head=0.0,
    tail=0.0,
    yaw=0.0,
    joints=None,
    velocity_time=0.1,
    contact_penalty=0.08,
):
    """Rank registrations by mean squared position, velocity and stance discrepancies.

    Trim at most tail seconds of A, skip at most head seconds of B. No speed
    changes. Distances are in metres. velocity_time converts m/s to metres,
    contact_penalty is the equivalent distance for a mask disagreement. These
    are editing preferences, not a calibrated perceptual quality function.
    """
    _compatible(a, b)
    params = (head, tail, velocity_time, contact_penalty)
    if not np.all(np.isfinite(params)) or min(params) < 0:
        raise ValueError("matching bounds and weights must be finite and nonnegative")
    n = round(seconds * a.fps)
    if not 2 <= n <= min(len(a), len(b)):
        raise ValueError("invalid match window")
    selection = list(range(len(a.rig))) if joints is None else [a.rig.index(k) for k in joints]
    if not selection or len(set(selection)) != len(selection):
        raise ValueError("select distinct joints")
    shared = sorted(a.contacts.keys() & b.contacts.keys())

    def tracks(c):
        pos = c.fk()[0]
        masks = np.stack([c.contacts[k] for k in shared], axis=1) if shared else None
        return pos[:, selection], pos[:, 0, [0, 2]], masks

    x, y = tracks(a), tracks(place(b, yaw))
    mid = (n - 1) // 2
    maximum = (min(len(a) - n, int(tail * a.fps)), min(len(b) - n, int(head * b.fps)))

    def window(data, offset):
        points, root, support = data
        p = points[offset : offset + n].copy()
        p[..., [0, 2]] -= root[offset + mid]
        v = np.diff(p, axis=0) * a.fps
        return p, v, support[offset : offset + n] if shared else None

    best = None
    for skip in range(maximum[1] + 1):
        p, v, m = window(y, skip)
        for trim in range(maximum[0] + 1):
            q, w, r = window(x, len(a) - n - trim)
            pos2 = float(np.mean(np.sum((q - p) ** 2, axis=-1)))
            vel2 = float(np.mean(np.sum((w - v) ** 2, axis=-1)))
            mismatch = float(np.mean(m != r)) if shared else None
            score = pos2 + velocity_time**2 * vel2 + contact_penalty**2 * (mismatch or 0)
            rank = (score, trim + skip, trim)
            if best is None or rank < best[0]:
                best = (
                    rank,
                    dict(
                        tail_frames=trim,
                        head_frames=skip,
                        overlap_frames=n,
                        position_rms_m=pos2**0.5,
                        velocity_rms_m_s=vel2**0.5,
                        contact_mismatch=mismatch,
                        cost_m=score**0.5,
                    ),
                )
    return best[1]
