"""Integer XYZ, inclusive boxes, positive Y up, positive Z south."""

import json
from numbers import Integral
import numpy as np
import nucleation as rust
from nucleation.arrays import set_blocks_array, region_array
from .registry import DATA_VERSION, VERSION, state


def point(xyz):
    if (
        not isinstance(xyz, (list, tuple, np.ndarray))
        or np.shape(xyz) != (3,)
        or any(
            isinstance(n, bool)
            or not isinstance(n, Integral)
            or not -30000000 <= n <= 30000000
            for n in xyz
        )
    ):
        error = TypeError(
            f"{VERSION} invalid position {xyz!r}, use three integer coordinates"
        )
        error.report = {
            "version": VERSION,
            "verdict": "违规",
            "issues": [
                dict(
                    position=repr(xyz),
                    block=None,
                    rule="position",
                    neighbor=None,
                    verdict="违规",
                    expected="三个在 ±30000000 范围内的整数",
                    why=str(error),
                    fix="传入 (x, y, z)，不要用布尔或浮点数",
                )
            ],
        }
        raise error
    return tuple(map(int, xyz))


def bounds(low, high):
    a, b = point(low), point(high)
    if any(lo > hi for lo, hi in zip(a, b)):
        raise ValueError(f"{VERSION} min {a} exceeds max {b}")
    return a, b


def grid(low, high):
    """Broadcastable x, y, z coordinate arrays for an inclusive box."""
    a, b = bounds(low, high)
    return np.ix_(*(np.arange(i, j + 1) for i, j in zip(a, b)))


def integer_array(raw):
    if not isinstance(raw, np.ndarray):
        values = np.asarray(raw, dtype=object)
        for i, value in enumerate(values.flat):
            if type(value) is bool or not isinstance(value, Integral):
                raise TypeError(
                    f"{VERSION}: element {i} is {value!r}, expected integer"
                )
    return np.asarray(raw)


class Scene:
    """One native schematic. Insert individual blocks or indexed batches."""

    def __init__(self, name="Build Everything"):
        self._native = rust.Schematic.create(name)
        self._native.set_mc_version(DATA_VERSION)
        self._native.set_source_data_version(DATA_VERSION)
        self._native.set_lm_version(6)

    def put(self, xyz, block):
        """Place a state at (x,y,z). Use air to carve."""
        pos = point(xyz)
        self._native.set_block(*pos, state(block, pos))

    def box(self, low, high, block):
        """Solid cuboid including both corners."""
        a, b = bounds(low, high)
        value = state(block, a)
        if "[" in value:
            coords = np.broadcast_arrays(*grid(a, b))
            set_blocks_array(
                self._native, np.column_stack([c.ravel() for c in coords]), value
            )
        else:
            self._native.fill_cuboid(*a, *b, value)

    def paint(self, positions, palette, indices=None):
        """Paint Nx3 integer positions with a string or a palette and N indices."""
        pos = integer_array(positions)
        if pos.ndim != 2 or pos.shape[1] != 3 or pos.dtype.kind not in "iu":
            raise TypeError(
                f"{VERSION}: expected N×3 integer positions, got {pos.shape} {pos.dtype}"
            )
        if len(pos) and (pos.max() > 30000000 or pos.min() < -30000000):
            raise ValueError(f"{VERSION}: positions outside ±30000000")
        if indices is None:
            value = state(palette, tuple(pos[0].tolist()) if len(pos) else "palette")
            return set_blocks_array(self._native, pos, value) if len(pos) else 0
        idx = integer_array(indices)
        if (
            isinstance(palette, str)
            or not isinstance(palette, (list, tuple))
            or idx.shape != (len(pos),)
            or idx.dtype.kind not in "iu"
        ):
            raise TypeError(
                f"{VERSION}: use a list of states and one integer index per position"
            )
        bad = np.flatnonzero((idx < 0) | (idx >= len(palette)))
        if len(bad):
            i = bad[0]
            raise ValueError(
                f"{VERSION} at {pos[i].tolist()}: {idx[i]} outside palette of size {len(palette)}"
            )
        names = []
        for i, block in enumerate(palette):
            found = np.flatnonzero(idx == i)
            names.append(
                state(block, pos[found[0]].tolist() if len(found) else f"palette[{i}]")
            )
        return set_blocks_array(self._native, pos, names, idx) if len(pos) else 0

    def brush(self, origin, mask, palette, index=None):
        """Apply a 3D boolean mask. Index can be a broadcastable integer field."""
        mask = np.asarray(mask)
        if mask.dtype.kind != "b" or mask.ndim != 3:
            raise TypeError(f"{VERSION}: expected a boolean XYZ mask")
        pos = np.argwhere(mask) + point(origin)
        idx = (
            None
            if index is None
            else np.broadcast_to(integer_array(index), mask.shape)[mask]
        )
        return self.paint(pos, palette, idx)

    def get(self, xyz):
        """Read a block with all properties."""
        pos = point(xyz)
        try:
            value = self._native.get_block_string(*pos)
        except rust.NucleationError as exc:
            if exc.code != rust.NucleationError.NotFound:
                raise
            value = "air"
        return state(value or "air", pos)

    def snapshot(self):
        """Copy the current grid (indices, canonical palette, origin)."""
        if json.loads(self._native.region_names_json()) != ["Main"]:
            raise ValueError("Use one Main region per build")
        ids, names, origin = region_array(self._native)
        values = [state(n, f"palette[{i}]") for i, n in enumerate(names)]
        return ids, values, origin

    def commit(self, site="unknown"):
        """Validate this entire transaction before producing an immutable scene."""
        from base64 import b64decode

        return Verified._verify(
            self.snapshot(), site, lambda: b64decode(self._native.to_litematic_b64())
        )


class Verified:
    """A committed scene. Editing creates a new, uncommitted transaction."""

    __slots__ = ("__blob", "__hash", "__report")

    def __init__(self):
        raise TypeError("Use Scene.commit()")

    @classmethod
    def _verify(cls, expected, site, serialize):
        from .verify import audit, digest
        from .survival import require

        report = require(expected, site)
        blob = serialize()
        checked = audit(blob, expected)
        obj = object.__new__(cls)
        obj.__blob = blob
        obj.__hash = digest(checked)
        obj.__report = json.dumps(report)
        return obj

    @property
    def report(self):
        return json.loads(self.__report)

    @property
    def artifact_hash(self):
        from hashlib import sha256

        return sha256(self.__blob).hexdigest()

    @property
    def fingerprint(self):
        return self.__hash

    def snapshot(self):
        from .verify import audit, digest

        result = audit(self.__blob)
        if digest(result) != self.__hash:
            raise ValueError("Scene changed after validation")
        return result

    def edit(self):
        """Start an isolated transaction from these verified bytes."""
        from .verify import digest

        self.snapshot()
        draft = Scene()
        draft._native = rust.Schematic.from_litematic(self.__blob)
        if digest(draft.snapshot()) != self.__hash:
            raise ValueError("Native input differs from the verified snapshot")
        return draft

    def export(self, path):
        """Write a new .litematic or .schem without replacing existing files."""
        from pathlib import Path
        from .verify import verify_sponge
        import tempfile

        path = Path(path)
        snapshot = self.snapshot()
        if path.suffix == ".litematic":
            data = self.__blob
        elif path.suffix == ".schem":
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "export.schem"
                self.edit()._native.save_to_file(str(target))
                verify_sponge(target, snapshot)
                data = target.read_bytes()
        else:
            raise ValueError("Expected .litematic or .schem")
        with path.open("xb") as file:
            file.write(data)


def render_input(scene, clip=None):
    if type(scene) is not Verified:
        raise TypeError("Uncommitted scene. Use Scene.commit() before rendering")
    source = scene.edit()
    if clip is None:
        return source
    a, b = bounds(clip[:3], clip[3:])
    child = Scene("Section")
    child._native.copy_region(source._native, *a, *b, *a, "[]")
    return child
