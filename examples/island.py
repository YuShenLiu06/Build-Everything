"""Windward Observatory. South is the front door."""

import numpy as np
from build_everything import Scene, grid, noise, gradient, random_field, surface

if __package__:
    from .clock_interior import clock_interior
else:
    from clock_interior import clock_interior

ROCK = ["deepslate", "cobbled_deepslate", "tuff", "andesite", "stone", "cobblestone"]
MASONRY = [
    "stone_bricks",
    "cracked_stone_bricks",
    "andesite",
    "deepslate_bricks",
    "polished_andesite",
    "chiseled_stone_bricks",
    "smooth_stone",
    "cobblestone",
]
ROOF = ["oxidized_cut_copper", "weathered_cut_copper", "dark_prismarine"]


def terrain(s, seed):
    x, z = np.ogrid[-44:45, -36:37]
    rim = noise(x, 0, z, (10, 5, 9), seed, 3)
    radius = (
        np.hypot((x + 1) / 39, (z + 1) / 30)
        + 0.105 * rim
        + 0.04 * np.sin(x * 0.42 + z * 0.37)
    )

    def peak(cx, cz, w, h):
        return h * np.maximum(0, 1 - np.hypot(x - cx, z - cz) / w)

    mountain = np.maximum.reduce(
        [
            peak(-13, -12, 20, 29),
            peak(-22, -6, 13, 18),
            peak(-3, -18, 15, 22),
            peak(5, -17, 14, 14),
        ]
    )
    rough = noise(x, 0, z, (4, 3, 4), seed + 15, 3)
    flat = (x >= -7) & (x <= 24) & (z >= -6) & (z <= 16)
    top = np.where(
        flat, 54, np.floor(54 + rim * 3 + mountain * (1 + 0.18 * rough))
    ).astype(int)
    bottom = np.floor(
        54
        - 27 * np.maximum(0, 1 - np.maximum(radius, 0) ** 1.7)
        - 7 * rim
        - 5 * rough
        - peak(-6, 3, 10, 15)
        - peak(17, 3, 7, 13)
        - peak(-22, 1, 8, 11)
    ).astype(int)
    bottom = np.minimum(top - 2, bottom)
    x, y, z = grid((-44, 4, -36), (44, 94, 36))
    field = noise(x, y, z, (7, 10, 6), seed + 11, 2)
    solid = (
        (y <= top[:, None, :])
        & (y >= bottom[:, None, :] + 3 * field)
        & (radius[:, None, :] - 0.06 * field < 1)
    )
    px, py, pz = (np.argwhere(solid) + (-44, 4, -36)).T
    h = (py - 18) / 42
    strata = (
        h
        + 0.23 * noise(px, py, pz, (15, 7, 13), seed + 21, 2)
        + 0.07 * noise(px, py, pz, (4, 3, 5), seed + 22)
    )
    idx = gradient(strata, [0.23, 0.43, 0.61, 0.75, 0.95])
    cap = top[px + 44, pz + 36] - py
    soil = (cap <= 2) & (py < 58)
    skin = surface(solid, 2)[px + 44, py - 4, pz + 36]
    idx[skin & (py > 56)] = (
        gradient(
            field[px + 44, py - 4, pz + 36][skin & (py > 56)], [-0.52, -0.18, 0.32]
        )
        + 2
    )
    idx[soil] = 6
    idx[soil & (cap == 0)] = 7
    idx[(cap <= 1) & (py >= 72 + 3 * field[px + 44, py - 4, pz + 36])] = 8
    s.paint(
        np.column_stack([px, py, pz]), ROCK + ["dirt", "grass_block", "snow_block"], idx
    )
    return top, radius


def fir(s, x, y, z, h, seed):
    rng = np.random.default_rng(seed)
    wood = "spruce_log[axis=y]"
    s.box((x, y, z), (x, y + h - 2, z), wood)
    for j in range(2, h + 1):
        width = (1 - j / h) * h * 0.27 * (0.56 if j % 3 == 1 else 1) + 0.38
        r = int(np.ceil(width))
        dx, dy, dz = grid((-r, 0, -r), (r, 0, r))
        around = np.hypot(dx, dz)
        mask = (
            around < width + rng.uniform(-0.38, 0.48, (2 * r + 1, 1, 2 * r + 1))
        ) & ((around > 0) | (j >= h - 1))
        s.brush((x - r, y + j, z - r), mask, "spruce_leaves[persistent=true]")
    s.put((x, y + h, z), "spruce_leaves[persistent=true]")
    for dx, dz in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        s.put((x + dx, y + h - 2, z + dz), "spruce_leaves[persistent=true]")


def masonry(s, a, b, seed):
    x, y, z = grid(a, b)
    mortar = noise(x, y, z, (4.5, 3, 5), seed, 2)
    variant = np.where(mortar < -0.33, 2, np.where(mortar > 0.50, 3, 0))
    variant[
        (mortar > 0.31) & (mortar < 0.47) & (random_field(x, y, z, seed) < 0.42)
    ] = 1
    s.brush(a, np.ones_like(variant, dtype=bool), MASONRY, variant)


def spire(s, x, y, z, r, seed):
    for j in range(2 * r + 2):
        w = max(0, int(r * (1 - j / (2 * r + 2)) ** 1.5 + 0.55))
        for u in range(-w, w + 1):
            for v in range(-w, w + 1):
                d = max(abs(u), abs(v))
                if d < w - 1 or abs(u) + abs(v) > 1.6 * w + 0.35:
                    continue
                tile = (
                    ROOF[2]
                    if (j == 0 or abs(u) == abs(v))
                    else ROOF[int((u + 2 * v + seed + j // 3) % 7 < 2)]
                )
                s.put((x + u, y + j, z + v), tile)
    s.box((x, y + 2 * r + 1, z), (x, y + 2 * r + 4, z), "gold_block")
    s.put((x, y + 2 * r + 5, z), "lightning_rod[facing=up]")


def tower(s, x, z, y, r, h, seed):
    for j in range(h):
        w = r + int(j in (0, 1, h - 6, h - 1))
        for u in range(-w, w + 1):
            for v in range(-w, w + 1):
                d = abs(u) + abs(v)
                if d > w * 2 - 2 or (
                    j
                    and max(abs(u), abs(v)) < w
                    and d < w * 2 - 2
                    and j not in (h - 1, h - 6)
                ):
                    continue
                block = MASONRY[3 if j < 3 else 0]
                if j in (0, 1, h - 6, h - 1):
                    block = MASONRY[4]
                elif d == 2 * w - 2:
                    block = MASONRY[6]
                elif abs(u * v) == 0 and (4 <= j < 8 or h - 5 <= j <= h - 2):
                    block = "ochre_froglight"
                s.put((x + u, y + j, z + v), block)
    spire(s, x, y + h, z, r + 2, seed)


def pillar(s, x, y, z):
    """A full-height projection with a foot and a capital."""
    s.box((x - 1, y, z), (x + 1, y + 1, z), MASONRY[3])
    s.box((x, y + 2, z), (x, y + 10, z), MASONRY[6])
    s.put((x, y + 9, z), MASONRY[5])
    s.box((x - 1, y + 10, z), (x + 1, y + 11, z), MASONRY[4])


def window(s, x, y, z, outward):
    """Two-block bay on a Z-facing wall. Outward points north (-1) or south (+1)."""
    for t in range(2):
        s.box((x + t, y, z), (x + t, y + 5, z), "air")
        s.box((x + t, y, z - outward), (x + t, y + 5, z - outward), "ochre_froglight")
        s.put((x + t, y + 3, z), "dark_oak_planks")
        s.put(
            (x + t, y + 5, z),
            f"stone_brick_stairs[facing={'west' if t == 0 else 'east'},half=top]",
        )
        s.put((x + t, y - 1, z + outward), "smooth_stone_slab[type=top]")


def observatory(s, seed):
    s.box((-6, 54, -5), (21, 55, 13), MASONRY[7])
    s.box((-6, 56, -5), (21, 56, 13), MASONRY[4])
    masonry(s, (-4, 57, -3), (18, 68, 11), seed)
    s.box((-3, 57, -2), (17, 68, 10), "air")
    s.box((-3, 56, -2), (17, 56, 10), "spruce_planks")
    for x in range(-4, 19):
        for j in range(1, 11):
            for z in (-3, 11):
                if abs(x - 7) <= max(0, 13 - int(np.ceil(j / 0.77))):
                    s.put((x, 68 + j, z), "stone_bricks")
    for x in (-4, 1, 6, 11, 17):
        for z in (-4, 12):
            pillar(s, x, 57, z)
    for x in (-2, 3, 9, 14):
        for z in (-3, 11):
            window(s, x, 60, z, 1 if z > 0 else -1)
    for side in (-4, 18):
        for z in (0, 4, 8):
            s.box((side, 60, z), (side, 65, z + 1), "orange_stained_glass")
            s.box(
                (side + (1 if side > 0 else -1), 57, z - 1),
                (side + (1 if side > 0 else -1), 68, z - 1),
                "polished_andesite",
            )
    s.box((6, 57, 10), (8, 62, 13), "air")
    for x in (5, 9):
        s.box((x, 57, 12), (x, 62, 13), MASONRY[4])
        s.put((x, 62, 14), "lantern[hanging=true]")
    s.box((5, 63, 12), (9, 63, 14), MASONRY[5])
    for j in range(3):
        s.box(
            (4, 56 - j, 14 + j),
            (10, 56 - j, 14 + j),
            "stone_brick_stairs[facing=north]",
        )
    for i in range(14):
        y = 68 + int(i * 0.77)
        for sign in (-1, 1):
            x = 7 + sign * (13 - i)
            s.box((x, y, -5), (x, y, 13), ROOF[0 if i % 5 else 2])
            for z in (-5, -4, 4, 12, 13):
                s.put((x, y + 1, z), ROOF[2])
    s.box((7, 79, -6), (7, 79, 14), "dark_prismarine")
    for a in range(-3, 4):
        for b in range(-3, 4):
            if a * a + b * b > 10:
                continue
            block = (
                "gold_block"
                if a * a + b * b >= 6
                else ("sea_lantern" if a * b else "dark_prismarine")
            )
            s.put((7 + a, 71 + b, 12), block)
    tower(s, 17, -3, 55, 5, 26, seed)
    tower(s, -4, 10, 55, 4, 18, seed + 1)
    tower(s, 20, 10, 55, 3, 14, seed + 2)


def clock_gallery(s):
    """Project a clock bay out of the south wall. All dimensions are local to this example."""
    masonry(s,(2,64,12),(12,76,14), 52)
    s.box((3,65,11),(11,75,12),"air")
    for x in (2,12):
        s.box((x-1,55,13),(x+1,58,15),"deepslate_bricks")
        s.box((x,59,14),(x,75,15),"smooth_stone")
        s.box((x-1,65,14),(x+1,66,15),"polished_andesite")
        s.box((x-1,75,13),(x+1,76,16),"polished_andesite")
        s.put((x,65,16),"chiseled_stone_bricks")
        for h in (60,68,72):
            s.put((x, h, 16),"stone_brick_stairs[facing=north,half=top]")
    s.box((3,55,13),(11,56,15),"stone_bricks")
    s.box((4,57,12),(10,63,15),"air")
    for x in (4,10):
        s.box((x,57,13),(x,62,15),"polished_andesite")
        s.box((x,59,16),(x,62,16),"smooth_stone")
        s.put((x,62,17),"lantern[hanging=true]")
    for level in range(3):
        s.box((4,56-level,16+level),(10,56-level,16+level),"stone_brick_stairs[facing=north]")
        s.box((3,63+level,13),(11,63+level,17-level),"stone_bricks" if level else "deepslate_bricks")
    for x in (5,9):
        for z in (13,14,15):
            s.put((x,62,z),"stone_brick_stairs[half=top,facing="+("west" if x==5 else "east")+"]")
    for x in range(2,13):
        s.put((x,66,16),"smooth_stone_slab[type=top]")
        s.put((x,76,17),"dark_prismarine")
    for u in range(-5,6):
        for v in range(-5,6):
            d=u*u+v*v
            if d>25: continue
            s.put((7+u,71+v,15),"polished_blackstone" if d>18 else "calcite")
            if 15<=d<=22:
                s.put((7+u,71+v,16),"gold_block" if min(abs(u),abs(v))>0 else "polished_blackstone")
    for u,v in [(0,0),(-1,1),(-2,1),(-2,2),(1,1),(2,2),(2,3)]:
        s.put((7+u,71+v,16),"polished_blackstone")
    s.put((7,71,17),"gold_block")
    for j in range(7):
        for sign in (-1,1):
            x=7+sign*(6-j)
            s.box((x,77+j,8),(x,77+j,17),"oxidized_cut_copper")
            s.box((x,77+j,17),(x,77+j,18),"dark_prismarine")
        s.box((2+j,77+j,14),(12-j,77+j,15),"stone_bricks") if j<6 else None
    s.box((7,83,12),(7,85,12),"gold_block")
    for z in (0,4):
        s.box((18,60,z),(18,65,z+1),"air")
        s.box((17,60,z),(17,65,z+1),"ochre_froglight")


def settle_garden(s):
    """Choose final material states for this site before the atomic commit."""
    ids, palette, origin = s.snapshot()
    def mask(name):
        select=np.array([a.partition("[")[0]=="minecraft:"+name for a in palette])
        return select[ids]
    for kind in ("grass","dandelion","poppy","oxeye_daisy"):
        for q in np.argwhere(mask(kind)):
            xyz=q+origin
            if not s.get(xyz-(0,1,0)).startswith("minecraft:grass_block"):
                s.put(xyz,"air")
    for q in np.argwhere(mask("grass_block")):
        xyz=q+origin
        above=s.get(xyz+(0,1,0)).split("[")[0]
        if above[10:] not in ("air","grass","dandelion","poppy","oxeye_daisy","spruce_leaves"):
            s.put(xyz,"coarse_dirt")
    s.brush(origin,mask("dirt"),"coarse_dirt")
    s.brush(origin,mask("weathered_cut_copper"),"waxed_weathered_cut_copper")
    leaves=mask("spruce_leaves")
    reach=mask("spruce_log")
    distance=np.full_like(ids,7)
    for step in range(1,7):
        padded=np.pad(reach,1)
        adj=np.zeros_like(reach)
        for axis in range(3):
            for side in (slice(None,-2),slice(2,None)):
                parts=[slice(1,-1)]*3
                parts[axis]=side
                adj|=padded[tuple(parts)]
        reach=leaves & (distance==7) & adj
        distance[reach]=step
    s.brush(origin,leaves,[f"spruce_leaves[persistent=true,distance={i}]" for i in range(1,8)],distance-1)


def build(seed=42, trees=22, detail=True, interior=True):
    s = Scene("Windward Observatory")
    top, r = terrain(s, seed)
    rng = np.random.default_rng(seed)
    placed = []
    for x, z in rng.integers((-37, -27), (38, 28), size=(600, 2)):
        if len(placed) >= trees:
            break
        if -10 < x < 27 and -11 < z < 20 or (abs(x - 7) < 6 and z >= 16):
            continue
        y = top[x + 44, z + 36]
        if (
            r[x + 44, z + 36] > 0.88
            or y > 60
            or min([np.hypot(x - a, z - b) for a, b in placed] + [100]) < 5
        ):
            continue
        fir(s, x, y + 1, z, int(rng.integers(8, 17)), int(rng.integers(100000)))
        placed.append((x, z))
    for x, z in rng.integers((-37, -27), (38, 28), size=(900, 2)):
        if r[x + 44, z + 36] > 0.91 or (-8 < x < 24 and -6 < z < 17):
            continue
        y = top[x + 44, z + 36]
        if y < 58 and s.get((x, y + 1, z)) == "minecraft:air":
            s.put(
                (x, y + 1, z),
                rng.choice(
                    ["grass"] * 9 + ["poppy", "oxeye_daisy", "dandelion"]
                ).item(),
            )
    for z in range(16, 28):
        center = 7 + round(2 * np.sin((z - 16) / 4))
        for x in range(center - 2, center + 3):
            if r[x + 44, z + 36] < 0.94:
                y = top[x + 44, z + 36]
                s.put((x, y + 1, z), "air")
                s.box((x, 51, z), (x, 53, z), "stone")
                s.box((x, 55, z), (x, 58, z), "air")
                s.put((x, 54, z), "gravel" if (x + z) % 4 else "cobblestone")
    observatory(s, seed)
    if detail:
        clock_gallery(s)
        if interior:
            clock_interior(s)
    settle_garden(s)
    return s
