"""Composable NumPy fields. All functions accept broadcastable coordinates."""

from itertools import product
import numpy as np


def random_field(x, y, z, seed=0):
    """Position-stable pseudo-random values in [0,1)."""
    with np.errstate(over="ignore"):
        h = np.uint64(seed % 2**64)
        for a, k in zip((x, y, z), (0x1B873593, 0xCC9E2D51, 0x85EBCA6B)):
            h = h ^ (np.asarray(a).astype(np.uint64) * np.uint64(k))
        h = (h ^ (h >> 30)) * np.uint64(0xBF58476D1CE4E5B9)
        h = (h ^ (h >> 27)) * np.uint64(0x94D049BB133111EB)
        return ((h ^ (h >> 31)) >> 11).astype(float) * (1.0 / 2**53)


def noise(x, y, z, scale=(16, 8, 16), seed=0, octaves=1, gain=0.45):
    """Smooth seeded value noise in [-1,1]. Scale is wavelength per axis."""
    if (
        np.any(np.asarray(scale) <= 0)
        or len(scale) != 3
        or octaves < 1
        or not 0 <= gain <= 1
    ):
        raise ValueError("use three positive scales, octaves >= 1 and 0 <= gain <= 1")
    total = weight = 0
    for layer in range(octaves):
        p = [np.asarray(v) * (2**layer / s) for v, s in zip((x, y, z), scale)]
        lattice = [np.floor(v).astype(np.int64) for v in p]
        t = [v - i for v, i in zip(p, lattice)]
        u = [d * d * (3 - 2 * d) for d in t]
        for corner in product((0, 1), repeat=3):
            w = gain**layer
            for a, b in zip(u, corner):
                w = w * (a if b else 1 - a)
            n = random_field(
                *(i + b for i, b in zip(lattice, corner)), seed + layer * 7919
            )
            total = total + w * (2 * n - 1)
        weight += gain**layer
    return total / weight


def gradient(field, stops):
    """Turn a scalar field into palette indices using ordered boundaries."""
    return np.searchsorted(stops, field, side="right")


def surface(mask, depth=1):
    """Outer layers of a solid mask, including surfaces around cavities."""
    inside = np.asarray(mask, dtype=bool)
    for _ in range(depth):
        padded = np.pad(inside, 1)
        inside = inside.copy()
        for axis in range(3):
            for sl in (slice(0, -2), slice(2, None)):
                indices = [slice(1, -1)] * 3
                indices[axis] = sl
                inside &= padded[tuple(indices)]
    return mask & ~inside
