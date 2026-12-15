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
        raise TypeError(
            f"{VERSION} invalid position {xyz!r}, use three integer coordinates"
        )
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
        self.native = rust.Schematic.create(name)
        self.native.set_mc_version(DATA_VERSION)
        self.native.set_source_data_version(DATA_VERSION)
        self.native.set_lm_version(7)

    def put(self, xyz, block):
        """Place a state at (x,y,z). Use air to carve."""
        pos = point(xyz)
        self.native.set_block(*pos, state(block, pos))

    def box(self, low, high, block):
        """Solid cuboid including both corners."""
        a, b = bounds(low, high)
        value = state(block, a)
        if "[" in value:
            coords = np.broadcast_arrays(*grid(a, b))
            set_blocks_array(
                self.native, np.column_stack([c.ravel() for c in coords]), value
            )
        else:
            self.native.fill_cuboid(*a, *b, value)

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
            return set_blocks_array(self.native, pos, value) if len(pos) else 0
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
        return set_blocks_array(self.native, pos, names, idx) if len(pos) else 0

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
            value = self.native.get_block_string(*pos)
        except rust.NucleationError as exc:
            if exc.code != rust.NucleationError.NotFound:
                raise
            value = "air"
        return state(value or "air", pos)

    def snapshot(self):
        """Copy the current grid (indices, canonical palette, origin)."""
        if json.loads(self.native.region_names_json()) != ["Main"]:
            raise ValueError("Use one Main region per build")
        ids, names, origin = region_array(self.native)
        values = [state(n, f"palette[{i}]") for i, n in enumerate(names)]
        return ids, values, origin

    def clip(self, low, high):
        """Return a cutaway copy in the original coordinate system."""
        a, b = bounds(low, high)
        child = Scene("Section")
        child.native.copy_region(self.native, *a, *b, *a, "[]")
        return child
