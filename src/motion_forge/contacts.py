"""Localize support errors and compare floor annotations on a common timebase."""

import numpy as np

from .kinematics import runs
from .metrics import norm


def episodes(clip, *, floor=0.0):
    """Describe each half-open stance; frames index the second endpoint of a step."""
    if not np.isfinite(floor):
        raise ValueError("expected a finite floor")
    if not clip.contacts:
        return None
    pos = clip.fk()[0]
    segments = []
    for marker, mask in clip.contacts.items():
        point = pos[:, clip.rig.index(marker)]
        for first, stop in runs(mask):
            a, b = int(first), int(stop)
            horizontal = point[a:b, [0, 2]]
            root = pos[a:b, 0][:, [0, 2]]
            steps = norm(np.diff(horizontal, axis=0))
            y = point[a:b, 1] - floor
            # Distinguish a stationary multi-sample stance from a single observation.
            peak = int(np.argmax(steps)) if steps.size else None
            segments.append(
                dict(
                    marker=marker,
                    start=a,
                    stop=b,
                    open_start=a == 0,
                    open_end=b == len(clip),
                    sample_span_s=(b - a - 1) / clip.fps,
                    pairs=len(steps),
                    slide_path_m=float(steps.sum()) if steps.size else None,
                    slide_peak_m_s=float(steps[peak] * clip.fps) if steps.size else None,
                    slide_peak_frame=a + peak + 1 if steps.size else None,
                    displacement_xz_m=(horizontal[-1] - horizontal[0]).tolist()
                    if steps.size
                    else None,
                    root_path_m=(float(norm(np.diff(root, axis=0)).sum()) if steps.size else None),
                    min_height_m=float(y.min()),
                    max_height_m=float(y.max()),
                    min_height_frame=a + int(np.argmin(y)),
                    max_height_frame=a + int(np.argmax(y)),
                )
            )
    return sorted(segments, key=lambda seg: (seg["start"], seg["marker"]))


def _timing(deltas, nr, ne):
    x = np.array(deltas)
    return dict(
        matches=len(deltas),
        reference_unmatched=nr - len(deltas),
        estimate_unmatched=ne - len(deltas),
        median_signed_s=float(np.median(x)) if len(x) else None,
        mean_abs_s=float(np.abs(x).mean()) if len(x) else None,
        p95_abs_s=float(np.percentile(np.abs(x), 95)) if len(x) else None,
    )


def _match(reference, estimate, fps, tolerance):
    """Pair same-kind edges once, from the earliest compatible edge on each side."""
    i, j = 0, 0
    deltas = []
    while i < len(reference) and j < len(estimate):
        dt = (int(estimate[j]) - int(reference[i])) / fps
        if dt < -tolerance:
            j += 1
        elif dt > tolerance:
            i += 1
        else:
            deltas.append(dt)
            i += 1
            j += 1
    return deltas


def _counts(both, extra, missed, neither):
    return dict(
        both=both,
        extra=extra,
        missed=missed,
        neither=neither,
        precision=both / (both + extra) if both + extra else None,
        recall=both / (both + missed) if both + missed else None,
        iou=both / (both + extra + missed) if both + extra + missed else None,
    )


def agreement(reference, estimate, *, tolerance=0.100):
    """Compare masks only. Caller must confirm same motion, frame zero and marker meaning.

    Only the estimate's markers are compared; absent annotations are an error.
    The reference can be a plan and is not assumed to be sensor ground truth.
    """
    if (
        not estimate.contacts
        or not estimate.contacts.keys() <= reference.contacts.keys()
        or len(reference) != len(estimate)
        or abs(reference.fps - estimate.fps) > 1e-8
        or not 0 <= tolerance < np.inf
    ):
        raise ValueError("need matching marker annotations, frames and rates, finite tolerance")
    names = sorted(estimate.contacts)
    markers = {}
    totals = [0, 0, 0, 0]
    all_dt = {"onset": [], "release": []}
    edge_totals = {k: [0, 0] for k in all_dt}
    for name in names:
        a = reference.contacts[name]
        b = estimate.contacts[name]
        counts = [int(x.sum()) for x in (a & b, ~a & b, a & ~b, ~a & ~b)]
        markers[name] = _counts(*counts)
        totals = [x + y for x, y in zip(totals, counts, strict=True)]
        # Exclude edges beyond the recording, including held contact at frame zero.
        for label, direction in [("onset", 1), ("release", -1)]:
            r, e = [np.flatnonzero(np.diff(m.astype(int)) == direction) + 1 for m in (a, b)]
            dt = _match(r, e, reference.fps, tolerance)
            markers[name][label] = _timing(dt, len(r), len(e))
            all_dt[label].extend(dt)
            edge_totals[label][0] += len(r)
            edge_totals[label][1] += len(e)
    return dict(
        reference=reference.meta.get("contacts", "provided"),
        estimate=estimate.meta.get("contacts", "provided"),
        tolerance_s=tolerance,
        markers=markers,
        pooled={
            **_counts(*totals),
            **{label: _timing(dt, *edge_totals[label]) for label, dt in all_dt.items()},
        },
    )
