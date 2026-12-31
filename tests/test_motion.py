from dataclasses import replace

import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge import Clip, Rig
from motion_forge.kinematics import Limb, aim, limit, plant, solve_two_bone
from motion_forge.rigging import mirror, normalize, place, retarget
from motion_forge.rotation import angle, axis_angle, mul, rotate
from motion_forge.timeline import blend, join, loop, retime, stride

LEG = Limb("hip", "knee", "ankle")


def demo(n=41):
    rig = Rig(
        ["body", "hip", "knee", "ankle", "pad"],
        [-1, 0, 1, 2, 3],
        [[0, 1, 0], [0.1, 0, 0], [0, -0.6, 0], [0, -0.6, 0], [0, -0.05, 0.1]],
        ends=("pad",),
    )
    c = Clip.still(rig, n, 20)
    c.translations[:, 0, 2] = np.linspace(0, 0.4, n)
    c.contacts["pad"] = np.arange(n) < n // 2
    return c


def test_ik_target_rest_and_unreachable():
    c = demo(4)
    c.rig.rest[1] = axis_angle([1, 2, 3], 0.2)
    targets = np.array([[0.2, 0.1, 0.2], [0.1, -4, 0], [0.1, 1, c.root[2, 2]], [0.1, 1, 1]])
    d = solve_two_bone(c, LEG, targets)
    p = d.fk()[0]
    assert_allclose(p[[0, 2, 3], 3], targets[[0, 2, 3]], atol=1e-8)
    assert_allclose(np.linalg.norm(p[1, 3] - p[1, 1]), 1.2)
    assert_allclose(np.linalg.norm(p[:, 2] - p[:, 1], axis=-1), 0.6)
    assert_allclose(np.linalg.norm(p[:, 3] - p[:, 2], axis=-1), 0.6)
    bent = solve_two_bone(c, LEG, targets, flex=(10, 90)).fk()[0]
    assert_allclose(np.linalg.norm(bent[2, 3] - bent[2, 1]), np.sqrt(2) * 0.6)


def test_plant():
    c = demo()
    expected = c.fk()[0]
    d = plant(c, LEG, marker="pad")
    p = d.fk()[0]
    assert_allclose(p[:20, 4, 1], 0, atol=1e-9)
    assert_allclose(np.diff(p[:20, 4], axis=0), 0, atol=1e-9)
    assert_allclose(p[-1], expected[-1])
    assert_allclose(c.fk()[0], expected)


def test_look_and_clamp():
    c = demo()
    d = aim(c, "body", c.root + [4, 0, 0], max_degrees=45)
    assert_allclose(angle(d.local[:, 0]), np.pi / 4)
    c.local[:, 2] = mul(axis_angle([1, 0, 0], 1.1), axis_angle([0, 1, 0], -1.6))
    fixed = limit(c, "knee", [0, 1, 0], swing=30, twist=(-15, 10))
    expected = mul(axis_angle([1, 0, 0], np.pi / 6), axis_angle([0, 1, 0], -np.pi / 12))
    assert_allclose(fixed.local[0, 2], expected, atol=1e-10)


def test_mirror_with_pairs():
    rig = Rig(["root", "a", "b"], [-1, 0, 0], [[0.1, 1, 0], [1, 0, 0], [-1.1, 0, 0]])
    c = Clip.still(rig)
    c.local[0, 0] = axis_angle([0, 1, 0], 0.37)
    c.contacts["a"] = np.ones(1, bool)
    d = mirror(c, [("a", "b")])
    assert_allclose(d.fk()[0], c.fk()[0][:, [0, 2, 1]] * [-1, 1, 1])
    assert "b" in d.contacts
    assert_allclose(mirror(d, [("a", "b")]).fk()[0], c.fk()[0])


def test_normalize_place_and_retarget():
    c = demo()
    d = normalize(c, ["hip", "knee", "ankle"], length=2.4, forward=[1, 0, 0])
    assert_allclose(d.root[-1], [-0.8, 2, 0], atol=1e-8)
    assert_allclose(place(d, np.pi / 2, origin=(1, 2)).root[0], [1, 2, 2])
    target = replace(c.rig, offsets=c.rig.offsets * 2)
    c.local[:, 1] = axis_angle([1, 0, 0], np.linspace(0, 1, len(c)))
    m = {k: k for k in c.rig.names[:-1]}
    out = retarget(c, target, m, scale=2)
    assert_allclose(out.fk()[0], 2 * c.fk()[0], atol=1e-8)
    target.rest[1] = axis_angle([0, 1, 0], 0.7)
    turned = retarget(c, target, m)
    assert_allclose(
        rotate(turned.fk()[1][-1, 1], [1, 0, 0]),
        rotate(mul(c.local[-1, 1], target.rest[1]), [1, 0, 0]),
    )


def test_time_and_stride():
    c = demo()
    d = retime(c, 2, ramp_in=0.2, ramp_out=0.2, hold=0.3)
    assert len(d) == 27 and np.all(d.contacts["pad"][:5])
    assert d.root[1, 2] < d.root[10, 2] - d.root[9, 2]
    assert_allclose(d.root[-7:, 2], 0.4)
    assert_allclose(stride(d, 1.25).root[-1, 2], 0.5)
    assert len(retime(c, fps=40)) == 81
    assert len(retime(c.crop(0, 1), hold=0.25)) == 6


def test_join_loop_blend():
    c = demo()
    d = place(c, origin=(2, 4))
    joined = join(c, d, 0.3)
    assert len(joined) == 76
    assert_allclose(np.diff(joined.root[:, 2]), 0.01, atol=1e-9)
    assert_allclose(blend(c, d, 0.25).root, c.root + [0.5, 0, 1])
    c.local[:, 2] = axis_angle([1, 0, 0], np.linspace(0, 1, len(c)))
    cycle = loop(c, 0.4)
    p = cycle.fk()[0]
    assert_allclose(p[-1] - cycle.root[-1], p[0] - cycle.root[0], atol=1e-9)
    assert_allclose(np.diff(cycle.root[:, 2]), 0.01, atol=1e-9)
    assert cycle.contacts["pad"][0] == cycle.contacts["pad"][-1]


def test_reject_invalid_operations():
    c = demo()
    for call in [
        lambda: join(c, c, 3),
        lambda: loop(c, 2),
        lambda: blend(c, retime(c, 2), 0.1),
        lambda: stride(c, -1),
        lambda: mirror(c, [("body", "pad")]),
        lambda: retime(c, ramp_in=0.8, ramp_out=0.3),
        lambda: plant(c, LEG, marker="body"),
        lambda: normalize(c, ["body", "knee"]),
    ]:
        with pytest.raises(ValueError):
            call()


def test_end_site_contact_ik_and_mapping():
    c = demo()
    c.rig = replace(c.rig, ends=("pad",))
    mapped = retarget(c, c.rig, {k: k for k in c.rig.names})
    assert_allclose(mapped.contacts["pad"], c.contacts["pad"])
    d = plant(c, Limb("knee", "ankle", "pad"), floor=-0.18)
    assert_allclose(d.fk()[0][:20, 4, 1], -0.18, atol=1e-8)


def test_derived_edit_has_independent_arrays_and_provenance():
    c = demo()
    c.sources = [{"id": "input", "nested": {"x": 1}}]
    c.meta = {"labels": ["first"]}
    d = aim(c, "body", c.root + [1, 0, 1])
    d.translations[0, 0, 0] += 1
    d.contacts["pad"][0] = False
    d.sources[0]["nested"]["x"] = 9
    d.meta["labels"].append("added")
    d.rig.offsets[0, 0] = 50
    assert c.root[0, 0] == 0
    assert c.contacts["pad"][0]
    assert c.sources[0]["nested"]["x"] == 1
    assert c.meta["labels"] == ["first"]


def test_static_quaternion_double_cover():
    c = demo()
    b = demo()
    b.rig.rest[1] *= -1
    assert_allclose(blend(c, b, 0.5).fk()[0], c.fk()[0])
