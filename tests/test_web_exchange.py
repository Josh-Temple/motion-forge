"""Cross-check local browser codecs with the independent Python reference."""

import json
import shutil
import subprocess
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from motion_forge import Clip, Rig, bvh
from motion_forge.rigging import mirror

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js is optional for browser codec tests")
CODE = "\n".join(
    Path("viewer", name + ".js").read_text("utf-8") for name in ("bvh", "exchange", "diagnostics")
)


def run_js(command, value):
    js = CODE + '\nconst input=JSON.parse(require("node:fs").readFileSync(0,"utf8"));\n'
    result = subprocess.run(
        [NODE, "-e", js + command],
        input=json.dumps(value),
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def world_match(actual, expected, *, order=None):
    a, q = actual.fk()
    b, r = expected.fk()
    if order is not None:
        b, r = b[:, order], r[:, order]
    q = np.where((q * r).sum(-1, keepdims=True) < 0, -q, q)
    np.testing.assert_allclose(a, b, rtol=0, atol=2e-11)
    np.testing.assert_allclose(q, r, rtol=0, atol=2e-11)


def fixture():
    # Parent-before-child order need not be BVH traversal order.
    rng = np.random.default_rng(173)
    rest = np.vstack([Rotation.random(3, random_state=rng).as_quat(), [[0, 0, 0, 1]] * 2])
    rig = Rig(
        ("__proto__", "Left腕", "Right腕", "Left先", "Right先"),
        (-1, 0, 0, 1, 2),
        [[0, 1, 0], [2, 3, 0], [-2, 3, 0], [4, 0, -1], [-4, 0, -1]],
        rest,
        ("Left先", "Right先"),
    )
    c = Clip.still(rig, 17, 72)
    c.local[:, :3] = Rotation.random(51, random_state=rng).as_quat().reshape(17, 3, 4)
    c.translations[:, :3] = rng.normal(size=(17, 3, 3))
    c.contacts = {"Left先": np.arange(17) % 2 == 0, "__proto__": np.arange(17) >= 5}
    c.sources = [{"id": "a", "license": "not specified"}]
    c.meta = {"history": ["original"], "__proto__": {"polluted": 42}}
    return c


def test_asymmetric_rest_partial_masks_unusual_names_and_no_mutation():
    sample = fixture()
    obj, text, points, unchanged, clean = run_js(
        """
        const c=Forge.decode(JSON.stringify(input));
        const start=JSON.stringify(c.doc);
        const edits={first:2,last:14,reverse:true,speed:0.75,mirror:true};
        const obj=JSON.parse(Forge.json(c,edits));
        const out=Forge.bvh(c,edits);
        const arr=Forge.evaluate(c,true).map(r=>Array.from(r));
        console.log(JSON.stringify([obj,out,arr,start===JSON.stringify(c.doc),!({}).polluted]));
        """,
        sample.to_dict(),
    )
    assert unchanged and clean
    jsonschema.validate(obj, json.loads(Path("docs/clip.schema.json").read_text()))
    clip = Clip.from_dict(obj)
    paired = mirror(sample, [("Left腕", "Right腕"), ("Left先", "Right先")])
    np.testing.assert_allclose(
        np.array(points).reshape(17, 5, 3), paired.fk()[0], atol=1e-12, rtol=0
    )
    seq = slice(14, 1, -1)
    expected = Clip(paired.rig, 54, paired.local[seq], paired.translations[seq])
    assert clip.fps == expected.fps and clip.rig.names == sample.rig.names
    np.testing.assert_allclose(clip.rig.rest, sample.rig.rest, atol=1e-14)
    world_match(clip, expected)
    assert set(clip.contacts) == {"Right先", "__proto__"}
    for key, values in paired.contacts.items():
        np.testing.assert_array_equal(clip.contacts[key], values[seq])
    assert clip.sources == sample.sources
    assert clip.meta["__proto__"] == {"polluted": 42}
    assert clip.meta["history"][:-1] == ["original"]
    record = clip.meta["history"][-1]
    assert record["start"] == 2 and record["stop"] == 15 and record["reverse"]
    world_match(bvh.loads(text), expected, order=[0, 1, 3, 2, 4])


def test_intrinsic_zxy_at_both_poles_and_with_arbitrary_rest():
    rig = Rig(["pivot", "probe"], [-1, 0], [[0.3, 0, 0], [2.4, -0.02, 5]])
    rng = np.random.default_rng(14)
    n = 12005
    clip = Clip.still(rig, n, 60)
    angles = rng.uniform(-360, 360, (n, 3))
    angles[:4000, 1] = rng.choice([-90, 90], 4000) + rng.choice([0, 1e-13, 1e-10, -1e-8], 4000)
    clip.local[:, 0] = Rotation.from_euler("ZXY", angles, degrees=True).as_quat()
    clip.local[:, 1] = Rotation.random(n, random_state=rng).as_quat()
    clip.rig.rest[1] = Rotation.random(1, random_state=rng).as_quat()[0]
    output = run_js(
        """
        const c=Forge.decode(JSON.stringify(input));
        console.log(JSON.stringify(Forge.bvh(c,{first:0,last:c.rows.length-1,speed:1})));
        """,
        clip.to_dict(),
    )
    world_match(bvh.loads(output), clip)


def test_mixed_order_positions_are_rotated_before_scaling():
    sample = Path("tests/fixtures/branch.bvh").read_text()
    output = run_js(
        """
        const clip=BVH.decode(input), e={first:0,last:1,speed:1};
        let rejected=false;
        try { Forge.json(clip,e); } catch { rejected=true; }
        const docs=[1,0.01,0.001].map(scale=>JSON.parse(Forge.json(clip,e,{scale})));
        console.log(JSON.stringify([rejected,docs]));
        """,
        sample,
    )
    assert output[0]
    for doc, scale in zip(output[1], (1, 0.01, 0.001), strict=True):
        clip = Clip.from_dict(doc)
        assert clip.meta["history"][-1]["metres_per_unit"] == scale
        assert not clip.contacts and clip.sources[0]["kind"] == "unregistered"
        world_match(clip, bvh.loads(sample, scale=scale))


def test_invalid_documents_rejected_before_replacing_active_take():
    result = run_js(
        """
        const edits=[
          d=>d.version='motion-forge-plan/1',d=>d.space.up='+Z',d=>d.fps=true,d=>d.fps=0,
          d=>d.extra={},d=>d.rig.extra={},d=>d.rig.names[1]='__proto__',
          d=>d.rig.parents[1]=3,d=>d.rig.ends.push('Left腕'),d=>d.rig.rest[3]=[1,0,0,0],
          d=>d.translations.pop(),d=>d.local[3].pop(),d=>d.local[0][0]=[0,0,0,0],
          d=>d.local[3][4]=[0,0,1,0],d=>d.translations[0][3][1]=1,
          d=>d.translations[0][1][1]='1',d=>d.rig.offsets[0]=null,
          d=>d.contacts.Left先.pop(),d=>d.contacts.Left先[1]=0,d=>d.contacts.bogus=[],
          d=>d.meta.history={},d=>d.sources=[{}],d=>d.sources[0].id='',d=>d.meta.serial=1e23
        ];
        const accepted=edits.map((fn,i)=>{
          const copy=JSON.parse(JSON.stringify(input));
          fn(copy);
          try { Forge.decode(JSON.stringify(copy)); return i; }
          catch (err) { if(err instanceof TypeError) throw err; return -1; }
        });
        console.log(JSON.stringify(accepted.filter(i=>i>=0)));
        """,
        fixture().to_dict(),
    )
    assert result == []


@pytest.mark.parametrize("frames", [1, 2, 17])
@pytest.mark.parametrize("floor", [None, 0.25])
def test_browser_metrics_match_saved_clip_and_sparse_contacts(frames, floor):
    from motion_forge.contacts import episodes
    from motion_forge.metrics import quality, transition

    c = fixture().crop(0, frames)
    c.local[::2] *= -1
    report = run_js(
        """
        const c=Forge.decode(JSON.stringify(input.doc));
        const e={first:0,last:c.rows.length-1,mirror:true,reverse:true,speed:1.7};
        const doc=Forge.edited(c,e);
        console.log(JSON.stringify([doc, MotionCheck.measure(doc,input.floor)]));
        """,
        dict(doc=c.to_dict(), floor=floor),
    )
    saved = Clip.from_dict(report[0])
    check = report[1]
    expected = quality(saved, floor=floor or 0.0)
    change = transition(saved, 0, frames)
    expected["velocity_change_max_m_s"] = change["velocity_change_max_m_s"]
    expected["slide_peak_m_s"] = max(
        (e["slide_peak_m_s"] for e in episodes(saved) if e["pairs"]), default=None
    )
    if floor is None:
        expected["float_max_m"] = expected["penetration_max_m"] = None
    for k in ("support_pairs", "stances", "support_markers", "frames", "fps"):
        assert check[k] == expected[k]
    assert check["floor_m"] == floor
    for k, v in check["metrics"].items():
        if expected[k] is None:
            assert v is None and check["peaks"].get(k) is None
        else:
            assert v == pytest.approx(expected[k], abs=1e-10, rel=1e-12), k
    for key, j, t in (
        ("angle_step_max_deg", expected["peak_joint"], expected["peak_frame"]),
        (
            "velocity_change_max_m_s",
            change["velocity_change_joint"],
            change["velocity_change_frame"],
        ),
    ):
        if j is not None:
            assert check["peaks"][key]["joint"] == j
            assert check["peaks"][key]["frame"] == t


def test_browser_no_support_and_stationary_pairs():
    sample = Clip.still(fixture().rig, 3)
    result = run_js(
        """
        const c=Forge.decode(JSON.stringify(input));
        const missing=MotionCheck.measure(c.doc,0);
        c.doc.contacts={Left先:[false,true,true]};
        c.doc.local[1][0][3] = -1;
        console.log(JSON.stringify([missing,MotionCheck.measure(c.doc,0)]));
    """,
        sample.to_dict(),
    )
    missing, still = result
    assert missing["metrics"]["slide_mean_m_s"] is None
    assert missing["metrics"]["penetration_max_m"] is None
    assert missing["metrics"]["float_max_m"] is None
    assert still["metrics"]["slide_mean_m_s"] == still["metrics"]["angle_step_max_deg"] == 0
    assert still["peaks"]["slide_peak_m_s"]["frame"] == 2


@pytest.mark.parametrize("reflect", [False, True])
def test_rotation_order_uses_original_frames_and_own_axes_before_mirror(reflect):
    from motion_forge.posture import rotate_window

    c = fixture()
    changes = [
        ("Right腕", "Z", 23, 0, 6, 16),
        ("Right腕", "X", 50, 4, 9, 17),
        ("Right腕", "Y", -39, 1, 3, 15),
    ]
    expected = c
    items = []
    for name, axis, degrees, start, peak, stop in changes:
        expected = rotate_window(expected, name, axis, degrees, start, peak, stop)
        items.append(
            dict(joint=name, axis=axis, degrees=degrees, start=start, peak=peak, stop=stop)
        )
    if reflect:
        expected = mirror(expected, [("Left腕", "Right腕"), ("Left先", "Right先")])
    print_data = run_js(
        """
        const c=Forge.decode(JSON.stringify(input.doc)), before=JSON.stringify(c);
        const edits={rotations:input.rotations,mirror:input.reflect,reverse:true,first:2,last:13,speed:1.2};
        const points=Forge.preview(c,edits.mirror,edits.rotations).map(r=>Array.from(r));
        const doc=Forge.edited(c,edits), bvh=Forge.bvh(c,edits);
        console.log(JSON.stringify([points,doc,bvh,before===JSON.stringify(c)]));
        """,
        dict(doc=c.to_dict(), rotations=items, reflect=reflect),
    )
    points, doc, text, unchanged = print_data
    assert unchanged
    np.testing.assert_allclose(np.array(points).reshape(17, 5, 3), expected.fk()[0], atol=2e-11)
    seq = slice(13, 1, -1)
    cut = Clip(expected.rig, expected.fps * 1.2, expected.local[seq], expected.translations[seq])
    world_match(Clip.from_dict(doc), cut)
    world_match(bvh.loads(text), cut, order=[0, 1, 3, 2, 4])
    assert doc["meta"]["history"][-1]["rotations_before_edits"] == [
        {**i, "curve": "quintic"} for i in items
    ]
    for name, data in expected.contacts.items():
        np.testing.assert_array_equal(data[seq], doc["contacts"][name])


def test_mixed_bvh_positions_preserve_native_units_with_local_turns():
    from motion_forge.posture import rotate_window

    sample = Path("tests/fixtures/branch.bvh").read_text()
    sample = (
        sample.replace("Frames: 2", "Frames: 6") + "\n".join(sample.splitlines()[-2:] * 2) + "\n"
    )
    data = run_js(
        """
        const c=BVH.decode(input), saved=JSON.stringify(c.rows);
        const e={rotations:[{joint:'A:joint',axis:'Y',degrees:65,start:1,peak:3,stop:6}],
          first:0,last:5,mirror:false,reverse:false,speed:1};
        const points=Forge.preview(c,false,e.rotations).map(r=>Array.from(r));
        const doc=Forge.edited(c,e,{scale:0.01}), bvh=Forge.bvh(c,e,{scale:0.01});
        console.log(JSON.stringify([points,doc,bvh,saved===JSON.stringify(c.rows)]));
        """,
        sample,
    )
    points, doc, text, unchanged = data
    assert unchanged

    def expected(scale):
        return rotate_window(bvh.loads(sample, scale=scale), "A:joint", "Y", 65, 1, 3, 6)

    np.testing.assert_allclose(np.array(points).reshape(6, 5, 3), expected(1).fk()[0], atol=2e-11)
    world_match(Clip.from_dict(doc), expected(0.01))
    world_match(bvh.loads(text), expected(1))


def test_local_turn_validation_and_contact_guard_at_both_file_boundaries():
    result = run_js(
        """
        const c=Forge.decode(JSON.stringify(input)), good={joint:"Right腕",axis:"Y",degrees:32,start:2,peak:6,stop:13};
        const bad=[{joint:'Left腕'}, {joint:'Right先'}, {joint:'nope'}, {joint:'__proto__'},
          {degrees:0},{degrees:0.5},{degrees:NaN},{degrees:true},{degrees:91},{axis:'z'},{curve:'linear'},
          {start:-1},{peak:2},{peak:12},{stop:18},{stop:'17'},{peak:null},{start:2.5}];
        const plans=bad.map(s=>[{...good,...s}]).concat([[null],new Array(13).fill(good)]);
        const failed=[];
        for (const [i,rotations] of plans.entries()) {
          const e={rotations,first:15,last:16,speed:1,mirror:true};
          for (const fn of [()=>Forge.bvh(c,e),()=>Forge.json(c,e),()=>Forge.preview(c,true,rotations)]){
            try { fn(); failed.push(i); } catch(e) { if(e instanceof TypeError) throw e; }
          }
        }
        // Support at both unchanged boundary frames only.
        const plan=Forge.rotationPlan(c,[{...good,joint:"Left腕",start:4,peak:5,stop:7}]);
        console.log(JSON.stringify([failed,plan[0].joint]));
        """,
        fixture().to_dict(),
    )
    assert result == [[], "Left腕"]


def test_bundled_heading_and_posture_examples_in_the_preview():
    from motion_forge.authoring import generate
    from motion_forge.rotation import rotate
    from research.posture import apply

    recipes = json.loads(Path("examples/posture.json").read_text())
    for name, items in recipes.items():
        clip = apply(generate(name), items, "quintic")
        result = run_js(
            """
            const c=BVH.decode(input.raw);
            const keys=input.items.map(([joint,axis,degrees,start,peak,stop])=>({joint,axis,degrees,start,peak,stop}));
            const p=Forge.preview(c,false,keys);
            console.log(JSON.stringify([p.map(r=>Array.from(r)),p.map(r=>r.front)]));
            """,
            dict(raw=Path(f"assets/{name}.bvh").read_text(), items=items),
        )
        xyz, q = clip.fk()
        points = np.array(result[0]).reshape(xyz.shape)
        np.testing.assert_allclose(points, xyz, atol=1e-9, rtol=0)
        h, t = [clip.rig.index(j) for j in ("Head", "Head__end")]
        face = 0.41 * xyz[:, h] + 0.59 * xyz[:, t]
        guide = face + rotate(q[:, h], [0, 0, 0.104])
        np.testing.assert_allclose(
            np.array(result[1]), np.stack([face, guide], axis=1), atol=1e-9, rtol=0
        )
