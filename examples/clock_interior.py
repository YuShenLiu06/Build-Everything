"""An open clockwork hall with an accessible maintenance gallery."""

BRASS = "waxed_cut_copper"
IRON = "polished_blackstone"
BASE = "polished_blackstone_bricks"
STONE = "smooth_stone"
OAK = "dark_oak_planks"
INLAY = "cut_sandstone"
PATINA = "waxed_weathered_cut_copper"


def clockwork(s):
    # The large wheel is carried between masonry piers, with its shaft clear
    # of the back wall. Leave negative space between rim, spokes and hub.
    for x in (3, 11):
        s.box((x - 1, 57, -1), (x + 1, 57, 2), BASE)
        s.box((x, 58, 0), (x, 66, 0), "polished_basalt[axis=y]")
        s.box((x - 1, 64, 0), (x + 1, 65, 0), BASE)
        s.put((x, 64, 1), "chiseled_stone_bricks")
    s.box((3, 67, 0), (11, 67, 0), "dark_oak_log[axis=x]")
    for u in range(-3, 4):
        for v in range(-3, 4):
            distance = u * u + v * v
            if 7 <= distance <= 10:
                s.put((7 + u, 64 + v, 1), BRASS)
            if 0 < distance <= 4 and u * v == 0:
                s.put((7 + u, 64 + v, 1), PATINA)
    for dx, dy in (
        (-4, 0),
        (4, 0),
        (0, -4),
        (0, 4),
        (-3, -3),
        (-3, 3),
        (3, -3),
        (3, 3),
    ):
        s.put((7 + dx, 64 + dy, 1), "waxed_copper_block")
        if dx and dy:
            s.put((7 + dx, 64 + (2 if dy > 0 else -2), 1), IRON)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        s.put((2 + dx, 61 + dy, 1), BRASS)
    s.put((2, 61, 1), IRON)
    s.put((2, 61, 2), "gold_block")
    s.box((7, 64, 0), (7, 64, 2), "polished_basalt[axis=z]")
    s.put((7, 64, 3), "gold_block")
    s.box((7, 61, 3), (7, 63, 3), "chain[axis=y]")
    s.box((6, 59, 2), (8, 59, 2), BRASS)
    s.put((7, 58, 2), BRASS)
    s.put((7, 60, 3), BRASS)
    s.put((7, 59, 3), "gold_block")


def gallery(s):
    # Two-block-wide stair begins at the south end. The high landing leads
    # north to a service platform alongside the wheel.
    for step in range(6):
        y, z = 57 + step, 8 - step
        s.box((13, y, z), (14, y, z), "dark_oak_stairs[facing=north]")
        if step:
            s.box((13, y - 1, z), (14, y - 1, z), OAK)
        s.put((15, y, z), "dark_oak_log[axis=x]")
    s.box((11, 62, -1), (15, 62, 2), OAK)
    s.box((15, 57, -1), (15, 61, -1), "dark_oak_log[axis=y]")
    s.box((11, 62, -1), (15, 62, -1), "dark_oak_log[axis=x]")
    # Open a passage through the older north-east tower wall, entirely
    # behind the main hall's exterior envelope.
    s.box((13, 63, 1), (14, 64, 2), "air")
    for x in (11, 15):
        s.put((x, 63, 2), "dark_oak_log[axis=y]")
        s.put((x, 64, 2), "dark_oak_slab[type=bottom]")
        s.put((x, 63, 0), "lantern")
    s.put((12, 63, 2), "dark_oak_fence[east=false,west=true]")
    s.put((12, 63, -1), "bookshelf")
    s.put((13, 63, -1), "bookshelf")
    s.put((14, 63, -1), "bookshelf")
    s.put((13, 64, -1), "dark_oak_slab[type=bottom]")


def furnish(s):
    # Center aisle stays open and leads from the existing southern entrance
    # to the clock. Benches and a chart table sit in the western side bay.
    s.box((6, 56, 3), (8, 56, 12), STONE)
    s.box((7, 56, 3), (7, 56, 12), INLAY)
    for z in (5, 9):
        s.put((6, 56, z), "yellow_glazed_terracotta[facing=east]")
        s.put((8, 56, z), "yellow_glazed_terracotta[facing=west]")
        s.box((0, 57, z), (3, 57, z), "spruce_stairs[facing=north]")
        s.put((-1, 57, z), OAK)
        s.put((4, 57, z), OAK)
        s.put((-1, 58, z), "dark_oak_slab[type=bottom]")
        s.put((4, 58, z), "dark_oak_slab[type=bottom]")
    for dx in range(-3, 4):
        for dz in range(-3, 4):
            if abs(dx) + abs(dz) in (2, 3):
                s.put((7 + dx, 56, 7 + dz), "cyan_terracotta" if dx * dz else BRASS)
    # Inlaid star chart beside the benches.
    s.box((-1, 57, 0), (1, 57, 2), OAK)
    for x, z in ((-1, 0), (1, 0), (-1, 2), (1, 2)):
        s.put((x, 58, z), "dark_oak_slab[type=bottom]")
    for x, z, direction in (
        (0, 0, "north"),
        (1, 1, "east"),
        (0, 2, "south"),
        (-1, 1, "west"),
    ):
        s.put((x, 58, z), f"cyan_glazed_terracotta[facing={direction}]")
    s.put((0, 58, 1), "gold_block")
    s.put((-1, 59, 1), "lantern")
    s.box((-3, 57, 3), (-3, 58, 7), "bookshelf")
    s.box((-3, 59, 3), (-3, 59, 7), "spruce_slab[type=bottom]")
    for z in (4, 8):
        s.box((-1, 68, z), (15, 68, z), "dark_oak_log[axis=x]")
        for x in (1, 10):
            s.box((x, 65, z), (x, 67, z), "chain[axis=y]")
            s.put((x, 64, z), "lantern[hanging=true]")
    for x, z in ((3, 0), (11, 0), (0, 10), (11, 10)):
        s.put((x, 57, z), BASE)
        s.put((x, 58, z), "lantern")


def clock_interior(s):
    furnish(s)
    gallery(s)
    clockwork(s)
