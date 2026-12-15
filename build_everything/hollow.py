"""Remove only material buried behind an opaque, protected voxel shell."""

from collections import Counter

import numpy as np

from .registry import VERSION
from .scene import Verified, bounds

# Only vanilla full-cube, opaque terrain rock is eligible. Unknown blocks,
# panes, leaves, steps, soil, snow and fittings all count as protected space.
ROCK = {
    "minecraft:" + name
    for name in (
        "stone",
        "cobblestone",
        "andesite",
        "diorite",
        "granite",
        "deepslate",
        "cobbled_deepslate",
        "tuff",
        "calcite",
    )
}
STONE = "minecraft:stone"
AIR = "minecraft:air"
SNOW = {"minecraft:snow", "minecraft:snow_block"}


def box_bounds(region):
    if len(region) != 6:
        raise ValueError("A selection needs six integers: min XYZ, max XYZ")
    return bounds(region[:3], region[3:])


def in_box(box, point):
    low, high = box
    return all(a <= x <= b for a, x, b in zip(low, point, high))


def box_mask(shape, origin, box):
    mask = np.zeros(shape, dtype=bool)
    low, high = box
    slices = tuple(
        slice(max(0, lo - o), max(0, hi - o + 1))
        for lo, hi, o in zip(low, high, origin)
    )
    mask[slices] = True
    return mask


def erode(mask, thickness):
    """A 26-neighbor layer retains corners and diagonally exposed faces."""
    for _ in range(thickness):
        if not mask.any():
            break
        for axis in range(3):
            along = np.moveaxis(mask, axis, 0)
            layer = np.zeros_like(along)
            layer[1:-1] = along[:-2] & along[1:-1] & along[2:]
            mask = np.moveaxis(layer, 0, axis)
    return mask


def outside_air(air):
    """Six-connected air reachable from outside the enclosing scene box."""
    air = np.pad(air, 1, constant_values=True)
    reached = np.ones_like(air)
    reached[1:-1, 1:-1, 1:-1] = False
    while True:
        expanded = reached.copy()
        for axis in range(3):
            prev = np.moveaxis(reached, axis, 0)
            next_layer = np.moveaxis(expanded, axis, 0)
            next_layer[1:] |= prev[:-1]
            next_layer[:-1] |= prev[1:]
        expanded &= air
        if np.array_equal(expanded, reached):
            return reached
        reached = expanded


def snow_check(snapshot):
    """Find each lowest snow cell of every separate vertical snow run."""
    ids, names, _ = snapshot
    snow = np.array([name.partition("[")[0] in SNOW for name in names])[ids]
    below = np.zeros_like(snow)
    below[:, 1:, :] = snow[:, :-1, :]
    ends = np.argwhere(snow & ~below)
    pads = ends - (0, 1, 0)
    underneath = [names[ids[tuple(p)]] if p[1] >= 0 else AIR for p in pads]
    exposed = 0
    if len(pads):
        outside = outside_air(ids == 0)
        for x, y, z in pads:
            xp, yp, zp = x + 1, y + 1, z + 1
            exposed += int(
                y < 0
                or outside[xp, yp, zp]
                or outside[xp - 1, yp, zp]
                or outside[xp + 1, yp, zp]
                or outside[xp, yp - 1, zp]
                or outside[xp, yp + 1, zp]
                or outside[xp, yp, zp - 1]
                or outside[xp, yp, zp + 1]
            )
    summary = {
        "snow_blocks": int(np.count_nonzero(snow)),
        "columns": len({(int(x), int(z)) for x, _, z in ends}),
        "runs": len(ends),
        "bottom_materials": dict(sorted(Counter(underneath).items())),
        "missing_support": underneath.count(AIR),
        "missing_stone": sum(name != STONE for name in underneath),
        "support_positions_exposed_to_outside": exposed,
    }
    return pads, underneath, summary


def plan(scene, region=None, thickness=1, protect=(), snow_foundation=False):
    """Create a private, uncommitted edit and a material estimate."""
    if type(scene) is not Verified:
        raise TypeError(
            "Hollow requires a verified source. Commit the source scene first"
        )
    if type(thickness) is not int or thickness < 1:
        raise ValueError("Shell thickness must be a positive integer")
    if type(snow_foundation) is not bool:
        raise TypeError("snow_foundation must be true or false")
    ids, names, origin = scene.snapshot()
    editable = None if region is None else box_bounds(region)
    protected = [box_bounds(keep) for keep in protect]
    selected = (
        np.ones(ids.shape, dtype=bool)
        if editable is None
        else box_mask(ids.shape, origin, editable)
    )
    for keep in protected:
        selected &= ~box_mask(ids.shape, origin, keep)

    # Erode against every already visible or uncertain cell, even air trapped
    # inside a closed room. Include a halo around the selection and protections.
    rock = np.array([block.partition("[")[0] in ROCK for block in names])[ids]
    allowed = rock & selected
    pads, underneath, snow_before = snow_check((ids, names, origin))
    replacements = []
    if snow_foundation:
        for local, previous in zip(pads, underneath):
            p = tuple(local)
            world = tuple(map(int, local + origin))
            if previous != STONE:
                if (editable is not None and not in_box(editable, world)) or any(
                    in_box(keep, world) for keep in protected
                ):
                    raise ValueError(
                        f"Snow foundation at {world} is outside the editable selection"
                    )
                if previous not in ROCK and previous != AIR:
                    raise ValueError(
                        f"Snow foundation at {world} would overwrite protected {previous}"
                    )
                if p[1] < 0 and scene.report["site"] != "air":
                    raise ValueError(f"Unknown site below snow foundation at {world}")
                replacements.append((world, previous))
            if p[1] >= 0:
                allowed[p] = False
    removed = erode(allowed, thickness)
    edit = scene.edit()
    coordinates = np.argwhere(removed) + origin
    if len(coordinates):
        edit.paint(coordinates, AIR)
    for world, _ in replacements:
        edit.put(world, STONE)
    snow_after = snow_check(edit.snapshot())[2]
    if snow_foundation and snow_after["missing_stone"]:
        raise RuntimeError("Snow foundation was not fully retained")

    cuts = {
        names[i]: int(n)
        for i, n in enumerate(np.bincount(ids[removed], minlength=len(names)))
        if n
    }
    added = Counter({STONE: len(replacements)}) if replacements else Counter()
    replaced = Counter(previous for _, previous in replacements if previous != AIR)
    saved = Counter(cuts)
    saved.update(replaced)
    saved.subtract(added)
    report = {
        "version": VERSION,
        "source_scene_sha256": scene.fingerprint,
        "region": region,
        "protect": protect,
        "thickness": thickness,
        "removed": len(coordinates),
        "removed_by_state": cuts,
        "snow_before": snow_before,
        "snow_after": snow_after,
        "snow_foundation": {
            "applied": snow_foundation,
            "placed_stone": len(replacements),
            "replaced_by_state": dict(replaced),
            "previously_air": len(replacements) - sum(replaced.values()),
            "modified_positions": [list(world) for world, _ in replacements],
        },
        "net_saved": sum(saved.values()),
        "net_saved_by_state": {
            block: count for block, count in sorted(saved.items()) if count
        },
    }
    return edit, report


def hollow(scene, **options):
    """Check the processed edit before returning a new scene and its estimate."""
    edit, report = plan(scene, **options)
    checked = edit.commit(site=scene.report["site"])
    return checked, {
        **report,
        "result_scene_sha256": checked.fingerprint,
        "survival": checked.report,
    }
