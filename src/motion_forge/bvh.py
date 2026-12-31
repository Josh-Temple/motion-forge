"""BVH decoder/encoder. Preserve sampled transforms, not Euler representations."""

import io
import re
import warnings

import numpy as np
from scipy.spatial.transform import Rotation

from .model import Clip, Rig
from .rotation import axis_angle, identity, mul, rotate


def _space(scale, basis):
    # Coordinates are column vectors: forge = scale * basis @ file.
    basis = np.eye(3) if basis is None else np.asarray(basis, dtype=float)
    if basis.shape != (3, 3) or not np.allclose(basis.T @ basis, np.eye(3), atol=1e-8, rtol=0):
        raise ValueError("basis must be orthogonal")
    if not 0 < scale < np.inf:
        raise ValueError("scale must be positive metres per BVH unit")
    return basis


class _Hierarchy:
    def __init__(self, header):
        self.tokens = re.findall(r"[^\s{}]+|[{}]", header)[::-1]
        self.names, self.parents, self.offsets, self.channels, self.ends = [], [], [], [], []
        self.pop("HIERARCHY")
        self.pop("ROOT")
        self.joint(-1)
        # Allocate synthetic names only after all actual names are known.
        for i, name in enumerate(self.names):
            if name is None:
                candidate = self.names[self.parents[i]] + "__end"
                while candidate in self.names:
                    candidate += "_"
                self.names[i] = candidate
                self.ends.append(candidate)
        if self.tokens:
            raise ValueError("unexpected hierarchy tokens")

    def pop(self, expected=None):
        if not self.tokens:
            raise ValueError("truncated hierarchy")
        token = self.tokens.pop()
        if expected and expected != token:
            raise ValueError(f"expected {expected}, got {token}")
        return token

    def joint(self, parent, end=False):
        i = len(self.names)
        if end:
            name = None
            self.pop("{")
        else:
            words = []
            while (token := self.pop()) != "{":
                words.append(token)
            name = " ".join(words)
        self.names.append(name)
        self.parents.append(parent)
        self.pop("OFFSET")
        self.offsets.append([float(self.pop()) for _ in range(3)])
        if end:
            self.channels.append([])
            self.pop("}")
            return
        self.pop("CHANNELS")
        n = int(self.pop())
        if not 0 <= n <= 6:
            raise ValueError("expected 0 to 6 channels per joint")
        channels = [self.pop() for _ in range(n)]
        if len(set(channels)) != n or any(
            not re.fullmatch("[XYZ](position|rotation)", c) for c in channels
        ):
            raise ValueError(f"unsupported or duplicate channels on {name}")
        self.channels.append(channels)
        while (token := self.pop()) != "}":
            if token == "End":
                self.pop("Site")
                self.joint(i, end=True)
            elif token == "JOINT":
                self.joint(i)
            else:
                raise ValueError(f"unexpected node {token}")


def loads(text, *, scale=1.0, basis=None, source="memory.bvh"):
    """Decode intrinsic Euler channels in declared order, angles in degrees."""
    b = _space(scale, basis)
    match = re.search(
        r"(?m)^\s*MOTION\s+Frames\s*:\s*(\d+)\s+Frame\s+Time\s*:\s*(\S+)[ \t]*\r?\n", text
    )
    if not match:
        raise ValueError("missing MOTION / Frames / Frame Time")
    h = _Hierarchy(text[: match.start()].lstrip("\ufeff"))
    frames, dt = int(match[1]), float(match[2])
    if not frames or not 0 < dt < np.inf:
        raise ValueError("invalid frame count or interval")
    data = np.loadtxt(io.StringIO(text[match.end() :]), ndmin=2, comments=None)
    if data.shape != (frames, sum(map(len, h.channels))) or not np.isfinite(data).all():
        raise ValueError(f"invalid frame data or channel count: {data.shape}")

    rig = Rig(h.names, h.parents, np.array(h.offsets) @ b.T * scale, ends=h.ends)
    q = identity(frames, len(rig))
    t = np.zeros((frames, len(rig), 3))
    k = 0
    for j, channels in enumerate(h.channels):
        for c in channels:
            axis = np.eye(3)["XYZ".index(c[0])]
            if c.endswith("position"):
                t[:, j] += rotate(q[:, j], data[:, k, None] * axis)
            else:
                q[:, j] = mul(q[:, j], axis_angle(axis, np.deg2rad(data[:, k])))
            k += 1
    # The quaternion vector is an axial vector, including under reflection.
    q[..., :3] = q[..., :3] @ b.T * np.linalg.det(b)
    return Clip(
        rig,
        1 / dt,
        q,
        t @ b.T * scale,
        sources=[
            dict(id=source, format="BVH", metres_per_unit=scale, basis=b.tolist(), frame_time=dt)
        ],
        meta={"bvh_channels": dict(zip(rig.names, h.channels, strict=True))},
    )


def dumps(clip, *, scale=1.0, basis=None, order="ZXY"):
    """Write depth-first channels, baking rest rotations and dynamic offsets."""
    b = _space(scale, basis)
    if sorted(order) != list("XYZ"):
        raise ValueError("order must be a permutation of XYZ")
    rig = clip.rig
    q = mul(rig.rest, clip.local)
    q[..., :3] = q[..., :3] @ b * np.linalg.det(b)
    translations = clip.translations @ b / scale
    offsets = rig.offsets @ b / scale
    children = [[] for _ in rig.names]
    for j, p in enumerate(rig.parents[1:], 1):
        children[p].append(j)
    lines, tracks = ["HIERARCHY"], []

    def emit(j, pad):
        name = rig.names[j]
        if re.search(r"[{}\r\n]", name) or " ".join(name.split()) != name:
            raise ValueError("joint name cannot be represented in BVH")
        end = name in rig.ends
        label = "End Site" if end else ("JOINT " if j else "ROOT ") + name
        lines.extend([pad + label, pad + "{"])
        tab = pad + "  "
        lines.append(tab + "OFFSET " + " ".join(f"{v:.12g}" for v in offsets[j]))
        if not end:
            channels = []
            if j == 0 or np.any(translations[:, j]):
                channels += [a + "position" for a in "XYZ"]
                tracks.append(translations[:, j])
            channels += [a + "rotation" for a in order]
            lines.append(tab + f"CHANNELS {len(channels)} " + " ".join(channels))
            with warnings.catch_warnings():
                # scipy sets the third angle to zero at lock; rotation stays valid.
                warnings.filterwarnings("ignore", message="Gimbal lock detected.*")
                angles = Rotation.from_quat(q[:, j]).as_euler(order)
            tracks.append(np.rad2deg(np.unwrap(angles, axis=0)))
            for child in children[j]:
                emit(child, tab)
        lines.append(pad + "}")

    emit(0, "")
    lines.extend(["MOTION", f"Frames: {len(clip)}", f"Frame Time: {1 / clip.fps:.14g}"])
    out = io.StringIO()
    out.write("\n".join(lines) + "\n")
    np.savetxt(out, np.column_stack(tracks), fmt="%.11g")
    return out.getvalue().rstrip()
