"""Check the effect of local swing smoothing on task constraints and motion peaks."""

from pathlib import Path

import numpy as np

from motion_forge.authoring import ACTIONS, SUPPORTS, generate
from motion_forge.metrics import infer_contacts, norm, quality
from motion_forge.rotation import angle, inv, mul
from motion_forge.swing import _candidate

from .corpus import write_rows


def measurements(action, name, source, result, supports):
    original = source.fk()[0]
    pos = result.fk()[0]
    delta = norm(pos - original)
    stances = [delta[mask, source.rig.index(k)] for k, mask in source.contacts.items()]
    sole = [source.rig.index(k) for spec in supports for k in (spec.marker, *spec.sole)]
    estimated = infer_contacts(result, source.contacts)
    before = infer_contacts(source, source.contacts)
    changed = sum(np.count_nonzero(v != before.contacts[k]) for k, v in estimated.contacts.items())
    q = quality(result)
    return dict(
        action=action,
        fps=source.fps,
        method=name,
        angular_peak_deg_s=q["angular_peak_deg_s"],
        angular_accel_peak_deg_s2=q["angular_accel_peak_deg_s2"],
        velocity_change_m_s=norm(np.diff(pos, n=2, axis=0)).max() * source.fps,
        planned_slide_m_s=q["slide_mean_m_s"],
        planned_drift_m=max(shift.max(initial=0) for shift in stances),
        sole_penetration_m=max(0.0, -pos[:, sole, 1].min()),
        max_edit_m=delta.max(),
        max_edit_deg=np.rad2deg(angle(mul(inv(source.local), result.local))).max(),
        inferred_flips=changed,
        inferred_slide_m_s=quality(estimated)["slide_mean_m_s"],
    )


def initial():
    for action in ACTIONS:
        c = generate(action)
        yield measurements(action, "input", c, c, SUPPORTS)
        for lock in (False, True):
            result = _candidate(c, SUPPORTS, 0.020, lock=lock)
            yield measurements(action, "lock" if lock else "free", c, result, SUPPORTS)


if __name__ == "__main__":
    write_rows(Path("reports/swing_initial.csv"), list(initial()))
