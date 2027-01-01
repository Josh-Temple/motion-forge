import json
from dataclasses import replace
from itertools import permutations
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge import Clip, Rig, load, save
from motion_forge.bvh import dumps, loads
from motion_forge.rotation import angle, axis_angle, between, inv, mix, mul, rotate

HERE = Path(__file__).parent
TEXT = (HERE / "fixtures/branch.bvh").read_text()


def test_parser_against_known_transform():
    c = loads(TEXT)
    assert c.fps == 50
    assert c.rig.parents == (-1, 0, 1, 0, 3)
    # +90 Z maps local X to Y. A's translation follows its local X rotation.
    assert_allclose(
        c.fk()[0][0], [[3, 3, 6], [3, 5, 7], [4, 5, 7], [3, 1, 6], [1, 1, 6]], atol=1e-10
    )


@pytest.mark.parametrize("order", list(map("".join, permutations("XYZ"))))
@pytest.mark.parametrize(
    "basis", [np.eye(3), np.diag([-1, 1, 1]), [[1, 0, 0], [0, 0, 1], [0, -1, 0]]]
)
def test_bvh_roundtrip(order, basis):
    c = loads(TEXT, scale=0.01, basis=basis)
    c.rig.rest[0] = axis_angle([1, 2, 3], 1)
    back = loads(dumps(c, order=order, scale=0.01, basis=basis), scale=0.01, basis=basis)
    p, q = c.fk()
    r, s = back.fk()
    assert_allclose(p, r, atol=1e-9)
    assert_allclose(angle(mul(q, inv(s))), 0, atol=1e-9)


def test_not_depth_first():
    c = Clip.still(Rig(["root", "arm", "leg", "hand"], [-1, 0, 0, 1], np.eye(4, 3)))
    c.local[0, 1] = axis_angle([0, 0, 1], 1)
    c.local[0, 2] = axis_angle([0, 0, 1], 2)
    c.translations[0, 3] = [1, 2, 3]
    back = loads(dumps(c))
    for j, k in enumerate(c.rig.names):
        assert_allclose(c.fk()[0][:, j], back.fk()[0][:, back.rig.index(k)], atol=1e-9)


def test_json_schema_and_metadata(tmp_path):
    c = loads(TEXT)
    c.contacts["B"] = np.array([False, True])
    dest = tmp_path / "fixture.json"
    save(c, dest)
    schema = json.loads((HERE.parent / "docs/clip.schema.json").read_text())
    jsonschema.validate(json.loads(dest.read_text()), schema)
    back = load(dest)
    assert back.sources == c.sources and back.meta == c.meta
    assert back.contacts["B"].tolist() == [False, True]
    assert_allclose(back.local, c.local)
    assert_allclose(back.translations, c.translations)
    obj = c.to_dict()
    obj["space"] = {"up": "Z"}
    with pytest.raises(ValueError):
        Clip.from_dict(obj)


@pytest.mark.parametrize(
    "old,new",
    [
        ("Frames: 2", "Frames: 1"),
        ("0.02", "0"),
        ("0.02", "nan"),
        ("JOINT B", "JOINT Pivot"),
        ("Zposition", "Xposition"),
        ("Yposition", "Xshift"),
        ("3 2 1", "3 2"),
        ("90 1", "nan 1"),
        ("OFFSET", "JUNK"),
    ],
)
def test_invalid_input(old, new):
    with pytest.raises(ValueError):
        loads(TEXT.replace(old, new))


def test_bad_shapes_and_semantics():
    c = loads(TEXT)
    for args in (
        dict(fps=-1),
        dict(local=c.local * 0),
        dict(contacts={"B": [0, 1]}),
        dict(translations=np.zeros((2, 3))),
        dict(sources=[{}]),
    ):
        with pytest.raises(ValueError):
            replace(c, **args)
    with pytest.raises(ValueError):
        replace(c.rig, parents=(-1, 0, 1, 4, 3))
    with pytest.raises(ValueError):
        loads(TEXT, basis=np.zeros((3, 3)))
    with pytest.raises(ValueError):
        c.crop(0, 3)


def test_rotation_edge_cases():
    a = np.array([0, 1, 0])
    q = between(a, -a)
    assert_allclose(rotate(q, a), -a)
    assert_allclose(mix(q, -q, 0.4), q)
    assert_allclose(mix(q, q, 0.3), q)


def test_dict_does_not_expose_coordinate_contract():
    obj = loads(TEXT).to_dict()
    obj["space"]["up"] = "+Z"
    with pytest.raises(ValueError):
        Clip.from_dict(obj)
    assert loads(TEXT).to_dict()["space"]["up"] == "+Y"


def test_end_names_do_not_collide_with_later_joints():
    rig = Rig(["root", "a", "marker", "a__end"], [-1, 0, 1, 0], np.ones((4, 3)), ends=["marker"])
    back = loads(dumps(Clip.still(rig)))
    assert back.rig.names == ("root", "a", "a__end_", "a__end")
    assert back.rig.ends == ("a__end_",)


@pytest.mark.parametrize(
    "changes", [None, {"local": None}, {"contacts": []}, {"rig": []}, {"extra": "x"}]
)
def test_invalid_json_structure_is_a_format_error(changes):
    with pytest.raises(ValueError):
        Clip.from_dict([] if changes is None else {**loads(TEXT).to_dict(), **changes})


def test_rig_requires_named_complete_fields():
    c = loads(TEXT).to_dict()
    c["rig"].pop("rest")
    with pytest.raises(ValueError):
        Clip.from_dict(c)
    c = loads(TEXT).to_dict()
    c["local"][0][1][0] = "0"
    with pytest.raises(ValueError):
        Clip.from_dict(c)
