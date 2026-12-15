import math
import unittest

import numpy as np

from build_everything import Scene
from build_everything.verify import digest
from examples.island import build
from tools.interior import select_view


class InteriorTest(unittest.TestCase):
    def test_regression_and_walking_clearance(self):
        original = build(interior=False).snapshot()
        self.assertEqual(
            digest(original),
            "54c74d70b4c416a911e14d07700ab73146d86ad1d25ba8da6a7ac90d4562d11b",
        )
        self.assertEqual(
            digest(build(detail=False).snapshot()),
            digest(build(detail=False, interior=False).snapshot()),
        )
        completed = build()
        ids, names, origin = completed.snapshot()
        previous, old_names, old_origin = original
        self.assertEqual(origin, old_origin)
        palette = {name: i for i, name in enumerate(dict.fromkeys(names + old_names))}
        current_labels = np.array([palette[name] for name in names])[ids]
        old_labels = np.array([palette[name] for name in old_names])[previous]
        changed = np.argwhere(current_labels != old_labels) + origin
        self.assertGreater(len(changed), 200)
        self.assertTrue(np.all(changed >= [-3, 56, -1]))
        self.assertTrue(np.all(changed <= [15, 68, 12]))

        for z in range(9, 16):
            for y in (57, 58):
                self.assertEqual(completed.get((7, y, z)), "minecraft:air")
        for step in range(6):
            for x in (13, 14):
                y, z = 57 + step, 8 - step
                self.assertIn("dark_oak_stairs[facing=north", completed.get((x, y, z)))
                for h in (1, 2):
                    self.assertEqual(completed.get((x, y + h, z)), "minecraft:air")
        for x in (13, 14):
            for z in (1, 2):
                self.assertEqual(completed.get((x, 63, z)), "minecraft:air")
                self.assertEqual(completed.get((x, 64, z)), "minecraft:air")

    def test_view_uses_actual_air_and_unobstructed_targets(self):
        room = Scene("Occlusion fixture")
        room.box((0, 0, 0), (6, 5, 8), "stone")
        room.box((1, 1, 1), (5, 4, 7), "air")
        room.put((3, 2, 1), "gold_block")
        room.box((1, 1, 3), (5, 4, 3), "stone")
        target = [(3, 2, 1)]
        with self.assertRaisesRegex(ValueError, "clear line of sight"):
            select_view(room.snapshot(), (1, 2, 4), (5, 3, 7), target)
        room.put((3, 2, 3), "air")
        pose, report = select_view(room.snapshot(), (3, 2, 4), (3, 2, 7), target)
        cell = tuple(map(math.floor, pose.position))
        self.assertEqual(cell, report["camera_cell"])
        self.assertEqual(room.get(cell), "minecraft:air")
        self.assertEqual(
            report["visible_subjects"],
            [{"position": target[0], "block": "minecraft:gold_block"}],
        )


if __name__ == "__main__":
    unittest.main()
