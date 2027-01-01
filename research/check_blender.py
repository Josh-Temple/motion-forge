"""Batch interoperability tests for this project's pure-armature Blender exports.

The small glTF check below intentionally only handles the dense float TRS channels
produced by this example. It is not a general glTF importer.
"""

import json
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from motion_forge import load
from motion_forge.rotation import matrices, mix

from .corpus import write_rows
from .viewer import ASSETS


def decode_glb(path, times):
    blob = path.read_bytes()
    header = struct.unpack_from("<4sIIII", blob)
    if header[:3] != (b"glTF", 2, len(blob)) or blob[16:20] != b"JSON":
        raise ValueError("invalid GLB")
    end = 20 + header[3]
    g = json.loads(blob[20:end])
    if blob[end + 4 : end + 8] != b"BIN\x00" or len(g["animations"]) != 1:
        raise ValueError("expected binary animation")

    def array(i):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        if a["componentType"] != 5126 or "byteStride" in v or "sparse" in a:
            raise ValueError("expected packed floats")
        offset = end + 8 + v.get("byteOffset", 0) + a.get("byteOffset", 0)
        n = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(blob, "<f4", count=a["count"] * n, offset=offset).reshape(-1, n)

    anim = g["animations"][0]
    nodes = g["nodes"]
    duration = 0.0
    for channel in anim["channels"]:
        sampler = anim["samplers"][channel["sampler"]]
        target = channel["target"]
        prop = target["path"]
        keys = array(sampler["input"]).ravel()
        if abs(keys[0]) > 1e-6 or not np.all(np.diff(keys) > 0):
            raise ValueError(f"unexpected GLB key times {keys[0]}")
        duration = max(duration, keys[-1])
        data = array(sampler["output"])
        lo = (np.searchsorted(keys, times + 1e-6, side="right") - 1).clip(0, len(keys) - 1)
        hi = np.minimum(lo + 1, len(keys) - 1)
        w = np.clip((times - keys[lo]) / np.maximum(1e-12, keys[hi] - keys[lo]), 0, 1)
        if sampler["interpolation"] == "STEP":
            value = data[lo]
        elif sampler["interpolation"] == "LINEAR":
            value = (
                mix(data[lo], data[hi], w)
                if prop == "rotation"
                else data[lo] + w[:, None] * (data[hi] - data[lo])
            )
        else:
            raise ValueError("unknown interpolation")
        nodes[target["node"]][prop] = value
    np.testing.assert_allclose(duration, times[-1], atol=1e-6)
    result = {}

    def walk(idx, parent):
        node = nodes[idx]
        local = np.tile(np.eye(4), (len(times), 1, 1))
        local[:, :3, 3] = node.get("translation", [0, 0, 0])
        r = matrices(np.asarray(node.get("rotation", [0, 0, 0, 1.0])))
        local[:, :3, :3] = r * np.asarray(node.get("scale", [1, 1, 1]))[..., None, :]
        world = parent @ local
        result[node["name"]] = world[:, :3, 3]
        for child in node.get("children", []):
            walk(child, world)

    for root in g["scenes"][g["scene"]]["nodes"]:
        walk(root, np.eye(4))
    return result


def check(action, *, keep_glb=None):
    if action not in ASSETS:
        raise ValueError("expected a distributed asset")
    if keep_glb is not None and keep_glb.exists():
        raise FileExistsError(keep_glb)
    bvh = Path("assets") / (action + ".bvh")
    c = load(bvh)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        run = subprocess.run(
            [
                "blender",
                "--background",
                "--threads",
                "2",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                "examples/blender_import.py",
                "--",
                bvh,
                "--blend",
                out / "clip.blend",
                "--audit",
                out / "audit.json",
                "--glb",
                out / "clip.glb",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if run.returncode:
            raise RuntimeError(run.stdout)
        if (out / "clip.blend").stat().st_size <= 0:
            raise ValueError("no native project written")
        audit = json.loads((out / "audit.json").read_text())
        if set(audit["names"]) != set(c.rig.names) - set(c.rig.ends):
            raise ValueError("joint name discrepancy")
        np.testing.assert_allclose(c.fps, audit["fps"], rtol=1e-6)
        pos = c.fk()[0][:, [c.rig.index(n) for n in audit["names"]]]
        blender_err = float(abs(pos[:, :, [0, 2, 1]] * [1, -1, 1] - audit["xyz"]).max())
        gltf = decode_glb(out / "clip.glb", np.arange(len(c)) / c.fps)
        gltf_err = float(abs(pos - np.stack([gltf[k] for k in audit["names"]], axis=1)).max())
        print(action, blender_err, gltf_err, flush=True)
        if not np.isfinite([blender_err, gltf_err]).all() or max(blender_err, gltf_err) > 1e-4:
            raise ValueError("position discrepancy above 0.1 mm")
        if keep_glb is not None:
            shutil.copyfile(out / "clip.glb", keep_glb)
        return dict(
            action=action,
            frames=len(c),
            joints=len(audit["names"]),
            blender_max_abs_m=blender_err,
            glb_max_abs_m=gltf_err,
        )


if __name__ == "__main__":
    write_rows(Path("reports/blender.csv"), [check(action) for action in ASSETS])
