"""Offline containment, append-only GLB changes and round-trip evidence."""

import hashlib
import json
import struct
from zipfile import ZipFile

import pytest

from motion_forge.multiped import example
from research.handoff import FILES, _header, add_end_sites, verify_archive
from research.viewer import ASSETS, read


def fixture(nodes, buffers=None):
    doc = dict(
        asset=dict(generator="fixture", version="2.0"),
        nodes=nodes,
        animations=[dict(name="test")],
        buffers=buffers or [dict(byteLength=4)],
    )
    content = json.dumps(doc).encode()
    content += b" " * (-len(content) % 4)
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 32 + len(content), len(content), b"JSON")
        + content
        + struct.pack("<I4s4s", 4, b"BIN\0", b"demo")
    )


def test_add_named_tips_without_changing_binary_and_support_switches():
    clip = example(3)
    before = fixture([dict(name=k) for k in clip.rig.names if k not in clip.rig.ends])
    result = add_end_sites(before, clip)
    doc, binary = _header(result)
    assert binary == _header(before)[1]
    assert len(doc["nodes"]) == len(clip.rig)
    by_name = {n["name"]: n for n in doc["nodes"]}
    for name in clip.rig.ends:
        node = by_name[name.removesuffix("Tip") + "Hinge"]
        assert doc["nodes"][node["children"][0]] == dict(name=name, translation=[0, 0.2, 0])
    labels = doc["animations"][0]["extras"]["motionForge"]
    assert labels["frames"] == 145
    assert labels["supportRanges"]["Left0Tip"][0] == [0, 5]
    with pytest.raises(ValueError, match="leaf bone"):
        add_end_sites(result, clip)


def test_reject_malformed_or_external_binary():
    glb = fixture([])
    for bad in [b"", glb[:-1], b"bad!" + glb[4:], fixture([], [dict(uri="other.bin")])]:
        with pytest.raises(ValueError):
            _header(bad)
    with pytest.raises(ValueError, match="ambiguous"):
        add_end_sites(fixture([dict(name="Body")] * 2), example(2))


def test_packaged_index_must_match_the_allowlist_and_every_file(tmp_path):
    path = tmp_path / "test.zip"
    names = FILES - {"index.json"}
    hashes = {k: hashlib.sha256(k.encode()).hexdigest() for k in names}

    def write():
        with ZipFile(path, "w") as zipped:
            for name in names:
                zipped.writestr(name, name)
            zipped.writestr(
                "index.json", json.dumps(dict(clips=dict.fromkeys(ASSETS), sha256=hashes))
            )

    write()
    verify_archive(path)
    with ZipFile(path, "a") as zipped:
        zipped.writestr("unreviewed.bvh", "stray")
    with pytest.raises(ValueError, match="unexpected"):
        verify_archive(path)
    hashes["glb/tripod.glb"] = "0" * 64
    write()
    with pytest.raises(ValueError, match="mismatched content"):
        verify_archive(path)


def test_full_transfer_evidence_covers_additional_endpoints():
    rows = read("transfer")
    assert tuple(r["action"] for r in rows) == ASSETS
    assert sum(int(r["frames"]) for r in rows) == 2983
    assert [int(r["ends"]) for r in rows] == [5] * 12 + [4, 6]
    for key in ("max_abs_m", "end_max_abs_m", "reimport_max_abs_m", "reimport_end_max_abs_m"):
        assert all(0 < float(row[key]) < 1e-4 for row in rows)
