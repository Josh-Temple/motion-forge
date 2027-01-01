import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge.robotics import XYZ, hinge_clip

mj = pytest.importorskip("mujoco")

MODEL = """<mujoco>
<compiler angle="radian" boundmass="0.01" boundinertia="0.001"/>
<worldbody>
  <body name="base" pos="1 2 3" quat="0.5 0.5 0.5 0.5">
    <freejoint/>
    <body name="joint" pos="2 0 1" quat="0.5 -0.5 -0.5 0.5">
      <joint name="roll" axis="1 0 0" range="-1 1" ref="-0.34"/>
      <joint name="pitch" axis="0 1 0"/>
      <body name="passive" pos="1 0 0">
        <site name="marker" pos="0 3 0"/>
      </body>
    </body>
  </body>
</worldbody>
</mujoco>"""


def test_multi_hinge_and_position_units():
    model = mj.MjModel.from_xml_string(MODEL)
    q = np.tile(model.qpos0, (20, 1))
    q[:, 0] += np.linspace(0, 2, 20)
    q[9:, 3:7] = [1, 0, 0, 0]
    q[:, -2] = np.linspace(-1, 1, 20)
    q[:, -1] = np.linspace(-0.8, 0.1, 20)
    c = hinge_clip(model, q, fps=120, sites=["marker"], scale=0.01)
    assert c.rig.parents == (-1, 0, 1, 2)
    assert c.rig.ends == ("marker",)
    p = c.fk()[0]
    data = mj.MjData(model)
    for i, row in enumerate(q):
        data.qpos[:] = row
        mj.mj_forward(model, data)
        assert_allclose(p[i, :3], data.xpos[1:][:, XYZ] * 0.01, atol=1e-12)
        assert_allclose(p[i, 3], data.site_xpos[0, XYZ] * 0.01, atol=1e-12)
    q[-1, -2] = 1.001
    with pytest.raises(ValueError, match="limits"):
        hinge_clip(model, q, fps=120)


@pytest.mark.parametrize("attr", ['type="slide"', 'pos="0 1 0"'])
def test_unsupported_joints_are_rejected(attr):
    xml = MODEL.replace('name="roll"', f'name="roll" {attr}')
    model = mj.MjModel.from_xml_string(xml)
    with pytest.raises(ValueError, match="centred hinges"):
        hinge_clip(model, model.qpos0[None], fps=60)
