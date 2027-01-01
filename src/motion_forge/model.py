"""Versioned, inspectable interchange model. Topological order, single root."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from .rotation import identity, mul, rotate, unit

VERSION = "motion-forge/1"
SPACE = dict(handedness="right", up="+Y", forward="+Z", length="m", rotation="xyzw")


def _floats(value, shape):
    raw = np.asarray(value)
    if raw.dtype.kind not in "iuf":
        raise ValueError("expected a numeric array")
    a = raw.astype(float, copy=True)
    if a.shape != shape or not np.all(np.isfinite(a)):
        raise ValueError(f"expected finite {shape}, received {a.shape}")
    return a


def _rotations(value, shape):
    a = _floats(value, (*shape, 4))
    if np.any(abs(np.linalg.norm(a, axis=-1) - 1) > 1e-4):
        raise ValueError("expected unit xyzw quaternions")
    return unit(a)


@dataclass
class Rig:
    names: tuple[str, ...]
    parents: tuple[int, ...]
    offsets: np.ndarray
    rest: np.ndarray | None = None
    ends: tuple[str, ...] = ()

    def __post_init__(self):
        self.names, self.parents, self.ends = (
            tuple(self.names),
            tuple(self.parents),
            tuple(self.ends),
        )
        n = len(self)
        if (
            not n
            or len(set(self.names)) != n
            or any(not isinstance(k, str) or not k.strip() for k in self.names)
        ):
            raise ValueError("joint names must be non-empty and unique")
        if (
            len(self.parents) != n
            or self.parents[0] != -1
            or any(type(p) is not int or (i and not 0 <= p < i) for i, p in enumerate(self.parents))
        ):
            raise ValueError("one root (-1), then parent indices strictly before children")
        if (
            not set(self.ends) <= set(self.names[1:])
            or len(set(self.ends)) != len(self.ends)
            or any(self.index(k) in self.parents for k in self.ends)
        ):
            raise ValueError("end sites must be distinct non-root leaves")
        self.offsets = _floats(self.offsets, (n, 3))
        self.rest = identity(n) if self.rest is None else _rotations(self.rest, (n,))

    @classmethod
    def from_dict(cls, obj):
        fields = {"names", "parents", "offsets", "rest", "ends"}
        if not isinstance(obj, dict) or obj.keys() != fields:
            raise ValueError("expected names, parents, offsets, rest and ends in rig")
        if not all(isinstance(obj[k], (list, tuple)) for k in fields):
            raise ValueError("rig fields must be arrays")
        if not all(isinstance(k, str) for k in (*obj["names"], *obj["ends"])):
            raise ValueError("expected joint names as strings")
        return cls(**obj)

    def index(self, name):
        return self.names.index(name)

    def __len__(self):
        return len(self.names)

    def to_dict(self):
        return dict(
            names=self.names,
            parents=self.parents,
            offsets=self.offsets.tolist(),
            rest=self.rest.tolist(),
            ends=self.ends,
        )


@dataclass
class Clip:
    rig: Rig
    fps: float
    local: np.ndarray
    translations: np.ndarray
    contacts: dict[str, np.ndarray] = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        if (
            isinstance(self.fps, bool)
            or not isinstance(self.fps, (int, float))
            or not (0 < self.fps < np.inf)
        ):
            raise ValueError("fps must be positive and finite")
        self.rig = deepcopy(self.rig)
        self.sources = deepcopy(self.sources)
        self.meta = deepcopy(self.meta)
        if not isinstance(self.rig, Rig) or not isinstance(self.contacts, dict):
            raise ValueError("expected a Rig and an object of contacts")
        if not isinstance(self.local, (np.ndarray, list, tuple)) or np.ndim(self.local) != 3:
            raise ValueError("expected [frame, joint, xyzw] local rotations")
        f, n = len(self), len(self.rig)
        if not f:
            raise ValueError("empty clip")
        self.local = _rotations(self.local, (f, n))
        self.translations = _floats(self.translations, (f, n, 3))
        self.contacts = {k: np.array(v, copy=True) for k, v in self.contacts.items()}
        for name, track in self.contacts.items():
            if name not in self.rig.names or track.shape != (f,) or track.dtype != bool:
                raise ValueError(f"invalid contact mask for {name}")
        if (
            not isinstance(self.meta, dict)
            or not isinstance(self.sources, list)
            or any(
                not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"]
                for d in self.sources
            )
        ):
            raise ValueError("invalid metadata or source (id required)")
        for name in self.rig.ends:
            j = self.rig.index(name)
            if (
                np.any(self.translations[:, j])
                or np.any(abs(self.local[:, j, :3]) > 1e-8)
                or np.any(abs(self.rig.rest[j, :3]) > 1e-8)
            ):
                raise ValueError("end sites have no channels or rest rotation")

    def __len__(self):
        return len(self.local)

    @property
    def root(self):
        return self.translations[:, 0] + self.rig.offsets[0]

    @property
    def duration(self):
        """Time between the first and last sample."""
        return (len(self) - 1) / self.fps

    @classmethod
    def still(cls, rig, frames=1, fps=30.0):
        return cls(rig, fps, identity(frames, len(rig)), np.zeros((frames, len(rig), 3)))

    def fk(self):
        """Return world position and world rotation arrays [frame, joint, component]."""
        pos = self.translations + self.rig.offsets
        q = mul(self.rig.rest, self.local)
        for j, p in enumerate(self.rig.parents):
            if p >= 0:
                pos[:, j] = pos[:, p] + rotate(q[:, p], pos[:, j])
                q[:, j] = mul(q[:, p], q[:, j])
        return pos, q

    def edited(self, operation, **changes):
        meta = dict(changes.pop("meta", self.meta))
        meta["history"] = [*meta.get("history", []), operation]
        return replace(self, meta=meta, **changes)

    def crop(self, start, stop):
        if not 0 <= start < stop <= len(self):
            raise ValueError("crop must be a non-empty half-open interval")
        return self.edited(
            f"crop {start}:{stop}",
            local=self.local[start:stop],
            translations=self.translations[start:stop].copy(),
            contacts={k: v[start:stop].copy() for k, v in self.contacts.items()},
        )

    def to_dict(self):
        return dict(
            version=VERSION,
            space=SPACE.copy(),
            rig=self.rig.to_dict(),
            fps=self.fps,
            local=self.local.tolist(),
            translations=self.translations.tolist(),
            contacts={k: v.tolist() for k, v in self.contacts.items()},
            sources=deepcopy(self.sources),
            meta=deepcopy(self.meta),
        )

    @classmethod
    def from_dict(cls, obj):
        if not isinstance(obj, dict) or obj.get("version") != VERSION or obj.get("space") != SPACE:
            raise ValueError("unknown format version or coordinate convention")
        fields = ("fps", "local", "translations", "contacts", "sources", "meta")
        if obj.keys() != {"version", "space", "rig", *fields}:
            raise ValueError("unexpected or missing clip field; store extensions in meta")
        return cls(Rig.from_dict(obj["rig"]), **{k: obj[k] for k in fields})


def save(clip, path, **bvh_options):
    path = Path(path)
    if path.suffix.lower() == ".bvh":
        from .bvh import dumps

        text = dumps(clip, **bvh_options)
    elif path.suffix.lower() == ".json":
        text = json.dumps(
            clip.to_dict(), ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
    else:
        raise ValueError("output must be .json or .bvh")
    path.write_text(text + "\n", encoding="utf-8")


def load(path, **bvh_options):
    path = Path(path)
    if path.suffix.lower() == ".bvh":
        from .bvh import loads

        return loads(path.read_text(encoding="utf-8-sig"), source=path.name, **bvh_options)
    if path.suffix.lower() == ".json":
        return Clip.from_dict(json.loads(path.read_text(encoding="utf-8")))
    raise ValueError("input must be .json or .bvh")


def load_rig(path, **bvh_options):
    """Read a standalone rig, or extract the rig from a clip."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and doc.get("version") == "motion-forge-rig/1":
            if doc.get("space") != SPACE or doc.keys() != {"version", "space", "rig"}:
                raise ValueError("expected canonical coordinates and a standalone rig")
            return Rig.from_dict(doc["rig"])
        return Clip.from_dict(doc).rig
    return load(path, **bvh_options).rig


def save_rig(rig, path):
    doc = {"version": "motion-forge-rig/1", "space": SPACE, "rig": rig.to_dict()}
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
