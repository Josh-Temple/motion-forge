"""Relative timing of cyclic limb excursions, independent of contact annotation."""

import numpy as np
from scipy.signal import find_peaks, savgol_filter
from scipy.spatial import ConvexHull, QhullError

from .rotation import inv, rotate


def _extrema(signal, distance, prominence):
    span = np.percentile(signal, 95) - np.percentile(signal, 5)
    if span <= 1e-10:
        return np.array([], dtype=int), np.array([], dtype=int)
    kwargs = {"distance": distance, "prominence": prominence * span}
    return find_peaks(-signal, **kwargs)[0], find_peaks(signal, **kwargs)[0]


def _intervals(low, high, bounds):
    """Only unambiguous trough-peak-trough cycles in the configured period range."""
    cycles = []
    for start, stop in zip(low[:-1], low[1:], strict=True):
        if not bounds[0] <= stop - start <= bounds[1]:
            continue
        peaks = high[(high > start) & (high < stop)]
        if len(peaks) == 1:
            cycles.append((int(start), int(peaks[0]), int(stop)))
    return cycles


def _phase(events, reference):
    # One vote per event. Retain phases around zero even if two nearby troughs
    # straddle a reference boundary. Exclude times outside a complete cycle.
    turns = []
    for a, _, b in reference:
        turns.extend((events[(events >= a) & (events < b)] - a) / (b - a))
    if len(turns) < 2:
        return len(turns), None, None
    z = np.mean(np.exp(2j * np.pi * np.asarray(turns)))
    mean = None if abs(z) < 1e-8 else float((np.angle(z) / (2 * np.pi)) % 1)
    return len(turns), mean, float(abs(z))


def cycles(tracks, fps, names, period_range, *, prominence=0.32):
    """Summarize forward displacement of each limb in a body frame.

    Input shape is (frames, limbs), larger values are further forward. The
    first column supplies the reference cycle. Positive lags are later in
    that cycle, in turns modulo one. No force or contact events are inferred.
    """
    tracks = np.asarray(tracks, dtype=float)
    names = list(names)
    if (
        tracks.ndim != 2
        or tracks.shape[1] != len(names)
        or not names
        or any(not isinstance(k, str) or not k for k in names)
        or len(set(names)) != len(names)
        or not np.isfinite(tracks).all()
    ):
        raise ValueError("expected finite frame-by-limb traces and unique limb names")
    bounds = np.asarray(period_range, dtype=float) * fps
    if (
        not np.isfinite(fps)
        or fps <= 0
        or bounds.shape != (2,)
        or not np.isfinite(bounds).all()
        or not 6 <= bounds[0] < bounds[1]
        or not 0 < prominence <= 1
        or len(tracks) <= bounds[0]
    ):
        raise ValueError("use a period range in seconds with at least 6 samples per cycle")
    width = int(round(bounds[0] / 2)) | 1
    filtered = savgol_filter(tracks, width, min(3, width - 1), axis=0)
    # Discard local extrema too close to be distinct strides.
    found = [_extrema(s, int(np.floor(bounds[0])), prominence) for s in filtered.T]
    reference = _intervals(*found[0], bounds)
    limbs = {}
    for key, (low, high) in zip(names, found, strict=True):
        valid = _intervals(low, high, bounds)
        events, lag, concentration = _phase(low, reference)
        limbs[key] = dict(
            troughs=int(len(low)),
            complete_cycles=len(valid),
            period_median_s=float(np.median([b - a for a, _, b in valid]) / fps) if valid else None,
            forward_fraction_median=(
                float(np.median([(h - a) / (b - a) for a, h, b in valid])) if valid else None
            ),
            phase_events=events,
            lag_turns=lag,
            concentration=concentration,
        )
    return dict(
        reference=names[0],
        period_range_s=[float(n) for n in period_range],
        smoothing_samples=width,
        prominence_fraction=prominence,
        limbs=limbs,
    )


def footprint(root, feet, support):
    """Horizontal root position vs. hull of supported points, without dynamics.

    Positive margins satisfy all inward half-plane inequalities. Outside a hull
    the most violated constraint need not be the Euclidean distance to it.
    Fewer than three noncollinear points give no polygon and are counted apart.
    """
    root = np.asarray(root, dtype=float)
    feet = np.asarray(feet, dtype=float)
    support = np.asarray(support)
    if (
        root.ndim != 2
        or root.shape[1] != 3
        or feet.ndim != 3
        or feet.shape[2] != 3
        or len(root) != len(feet)
        or support.shape != feet.shape[:2]
        or support.dtype.kind != "b"
        or not np.isfinite(root).all()
        or not np.isfinite(feet).all()
    ):
        raise ValueError("expected root (T,3), feet (T,N,3) and boolean support (T,N)")
    margins = []
    for point, markers, mask in zip(root, feet, support, strict=True):
        if np.count_nonzero(mask) < 3:
            continue
        # Centre first to avoid precision loss with large absolute root offsets.
        planar = (markers[mask] - point)[:, [0, 2]]
        try:
            eq = ConvexHull(planar).equations
        except QhullError:
            continue
        margins.append(float(-np.max(eq[:, -1])))
    return dict(
        polygon_frames=len(margins),
        no_polygon_frames=len(root) - len(margins),
        root_outside_frames=sum(x < -1e-9 for x in margins),
        root_min_margin_m=min(margins, default=None),
    )


def gait(clip, tips, period_range, *, prominence=0.32):
    """Measure root-local +Z excursions. Keep any supplied supports separate."""
    tips = list(tips)
    p, q = clip.fk()
    idx = [clip.rig.index(t) for t in tips]
    traces = rotate(inv(q[:, 0:1]), p[:, idx] - p[:, 0:1])[:, :, 2]
    result = cycles(traces, clip.fps, tips, period_range, prominence=prominence)
    result["simultaneous_contacts"] = None
    result["footprint"] = None
    if all(t in clip.contacts for t in tips):
        support = np.stack([clip.contacts[t] for t in tips], axis=1)
        count = support.sum(axis=1)
        result["footprint"] = footprint(p[:, 0], p[:, idx], support)
        result["simultaneous_contacts"] = {
            str(i): int(np.sum(count == i)) for i in range(len(tips) + 1)
        }
    return result
