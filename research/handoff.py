"""Pack only generated example assets. No source recordings or third-party avatars."""

import argparse
import hashlib
import json
import struct
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from motion_forge import load, save
from motion_forge.composition import compose
from motion_forge.kinematics import runs

from .check_blender import check, decode_glb
from .corpus import write_rows
from .showcase import PLAN, material, support_data
from .viewer import ASSETS

REFERENCES = {
    "README.md": Path("assets/EXCHANGE.md"),
    "turn_run.plan.json": PLAN,
    "clip.schema.json": Path("docs/clip.schema.json"),
    "plan.schema.json": Path("docs/plan.schema.json"),
}
FORMATS = ("bvh", "json", "glb")
FILES = frozenset(
    [
        *(f"{kind}/{key}.{kind}" for key in ASSETS for kind in FORMATS),
        *REFERENCES,
        "index.json",
    ]
)


def _header(blob):
    """Only accept the embedded, single-buffer armatures produced by our Blender example."""
    if len(blob) < 28:
        raise ValueError("short GLB")
    version, length, size = struct.unpack_from("<III", blob, 4)
    end = 20 + size
    if (
        blob[:4] != b"glTF"
        or version != 2
        or length != len(blob)
        or size % 4
        or blob[16:20] != b"JSON"
        or blob[end + 4 : end + 8] != b"BIN\0"
        or end + 8 + struct.unpack_from("<I", blob, end)[0] != length
    ):
        raise ValueError("invalid GLB v2 container")
    doc = json.loads(blob[20:end])
    if (
        len(doc["buffers"]) != 1
        or "uri" in doc["buffers"][0]
        or len(doc["animations"]) != 1
        or any(k in doc for k in ("meshes", "images", "textures", "extensionsUsed"))
    ):
        raise ValueError("expected a self-contained animation without geometry")
    return doc, blob[end:]


def add_end_sites(blob, clip):
    """A Blender stick extends along the bone's local +Y. Recover its tip as a named node."""
    doc, binary = _header(blob)
    nodes = doc["nodes"]
    lookup = {node["name"]: i for i, node in enumerate(nodes)}
    if len(lookup) != len(nodes):
        raise ValueError("ambiguous joint names")
    for name in clip.rig.ends:
        j = clip.rig.index(name)
        parent = clip.rig.names[clip.rig.parents[j]]
        if name in lookup or parent not in lookup or nodes[lookup[parent]].get("children"):
            raise ValueError(f"expected one unnamed end on a leaf bone: {parent}")
        length = float(np.linalg.norm(clip.rig.offsets[j]))
        nodes[lookup[parent]]["children"] = [len(nodes)]
        nodes.append(dict(name=name, translation=[0, length, 0]))
    doc["asset"]["generator"] += " + Motion Forge End Sites"
    doc["animations"][0].setdefault("extras", {})["motionForge"] = dict(
        fps=clip.fps,
        frames=len(clip),
        kind="procedural",
        supportRanges={k: runs(v).tolist() for k, v in clip.contacts.items()},
    )
    content = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode("utf-8")
    content += b" " * (-len(content) % 4)
    size = 20 + len(content) + len(binary)
    return struct.pack("<4sIII4s", b"glTF", 2, size, len(content), b"JSON") + content + binary


def verify_glb(path, clip):
    doc, _ = _header(path.read_bytes())
    labels = doc["animations"][0]["extras"]["motionForge"]
    if (
        labels["fps"] != clip.fps
        or labels["frames"] != len(clip)
        or labels["supportRanges"].keys() != clip.contacts.keys()
    ):
        raise ValueError("incompatible contact track labels or sample timing")
    for key, intervals in labels["supportRanges"].items():
        mask = np.zeros(len(clip), dtype=bool)
        for first, stop in intervals:
            if not 0 <= first < stop <= len(clip) or mask[first:stop].any():
                raise ValueError("invalid planned support")
            mask[first:stop] = True
        np.testing.assert_array_equal(mask, clip.contacts[key])
    gltf = decode_glb(path, np.arange(len(clip)) / clip.fps)
    actual = np.stack([gltf[k] for k in clip.rig.names], axis=1)
    error = abs(clip.fk()[0] - actual)
    if not np.isfinite(error).all() or error.max() > 1e-4:
        raise ValueError("GLB joint or end position discrepancy above 0.1 mm")
    ends = [clip.rig.index(k) for k in clip.rig.ends]
    return float(error.max()), float(error[:, ends].max())


def verify_reimport(directory, clips, rows):
    """Check Blender's own importer, including the new tip empties, at every sample."""
    audit = directory / "reimport"
    proc = subprocess.run(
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
            "examples/blender_glb_audit.py",
            "--",
            audit,
            *(directory / (key + ".glb") for key in clips),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if proc.returncode:
        raise RuntimeError(proc.stdout)
    for row in rows:
        key = row["action"]
        clip = clips[key]
        result = json.loads((audit / (key + ".json")).read_text("utf-8"))
        labels = result["names"]
        if sorted(labels) != sorted(clip.rig.names):
            raise ValueError(f"{key}: different joint names after GLB reimport")
        observed = np.asarray(result["xyz"])[:, [labels.index(k) for k in clip.rig.names]]
        expected = clip.fk()[0][:, :, [0, 2, 1]] * [1, -1, 1]
        np.testing.assert_allclose(observed, expected, atol=1e-4, rtol=0)
        error = np.abs(observed - expected)
        row["reimport_max_abs_m"] = float(error.max())
        row["reimport_end_max_abs_m"] = float(
            error[:, [clip.rig.index(k) for k in clip.rig.ends]].max()
        )


def verify_archive(path):
    with ZipFile(path) as zipped:
        if len(zipped.namelist()) != len(FILES) or set(zipped.namelist()) != FILES:
            raise ValueError("unexpected or missing exchange files")
        index = json.loads(zipped.read("index.json"))
        if list(index["clips"]) != list(ASSETS) or set(index["sha256"]) != FILES - {"index.json"}:
            raise ValueError("incomplete index")
        for name, digest in index["sha256"].items():
            data = zipped.read(name)
            if not data or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"mismatched content: {name}")


def package(output, *, report=None):
    """Recreate the authoring inputs, check each delivered format and zip the reviewed files."""
    if output.exists() or output.suffix.lower() != ".zip":
        raise ValueError("choose a new ZIP file")
    if report and (report.resolve() == output.resolve() or report.suffix.lower() != ".csv"):
        raise ValueError("choose a separate CSV for the report")
    turn, _ = compose(json.loads(PLAN.read_text("utf-8")))
    clips = material(turn)
    if tuple(clips) != ASSETS or any(
        not clip.sources or any(s["kind"] != "procedural" for s in clip.sources)
        for clip in clips.values()
    ):
        raise ValueError("the bundle is restricted to authored examples")
    support_data(clips)  # Verify the released BVHs including the End Site name mapping.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        tmp = Path(folder)
        files = dict(REFERENCES)
        items, rows = {}, []
        for key, clip in clips.items():
            common = tmp / (key + ".json")
            save(clip, common)
            saved = load(common)
            np.testing.assert_allclose(saved.fk()[0], clip.fk()[0], rtol=0, atol=1e-12)
            raw = tmp / (key + ".raw.glb")
            check(key, keep_glb=raw)
            final = tmp / (key + ".glb")
            final.write_bytes(add_end_sites(raw.read_bytes(), saved))
            error, end_error = verify_glb(final, saved)
            files["bvh/" + key + ".bvh"] = Path("assets", key + ".bvh")
            files["json/" + common.name] = common
            files["glb/" + final.name] = final
            items[key] = dict(
                frames=len(clip),
                fps=clip.fps,
                points=len(clip.rig),
                endSites=list(clip.rig.ends),
                supportMarkers=list(clip.contacts),
            )
            rows.append(
                dict(
                    action=key,
                    frames=len(clip),
                    points=len(clip.rig),
                    ends=len(clip.rig.ends),
                    support_tracks=len(clip.contacts),
                    max_abs_m=error,
                    end_max_abs_m=end_error,
                )
            )
        verify_reimport(tmp, clips, rows)
        index = dict(
            version="motion-forge-bundle/1",
            clips=items,
            sha256={
                name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()
            },
        )
        target = tmp / "bundle.zip"
        with ZipFile(target, "x") as zipped:
            for name, path in files.items():
                zipped.writestr(ZipInfo(name), path.read_bytes(), ZIP_DEFLATED, compresslevel=9)
            zipped.writestr(ZipInfo("index.json"), json.dumps(index, indent=2) + "\n", ZIP_DEFLATED)
        verify_archive(target)
        if report:
            write_rows(report, rows)
        target.rename(output)
    print(f"{len(rows)} clips in 3 formats, {output.stat().st_size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    package(args.output, report=args.report)
