import numpy as np
import pytest
from numpy.testing import assert_allclose

from motion_forge.bvh import dumps, loads
from motion_forge.metrics import quality
from motion_forge.multiped import example
from motion_forge.render import timed_board


@pytest.mark.parametrize("pairs", [2, 3])
def test_alternating_support(pairs):
    c = example(pairs)
    assert len(c.contacts) == pairs * 2
    contacts = np.stack(list(c.contacts.values()))
    assert contacts.sum(axis=0).min() == pairs
    assert contacts.sum(axis=0).max() == pairs * 2
    m = quality(c)
    assert m["slide_mean_m_s"] < 1e-9 and m["float_max_m"] < 1e-9
    assert m["penetration_max_m"] < 1e-9
    assert_allclose(loads(dumps(c)).fk()[0], c.fk()[0], atol=1e-8)
    assert timed_board([c]).frame(0).size == (400, 900)
