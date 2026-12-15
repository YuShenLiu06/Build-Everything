"""Java 1.20.1 snow coverage against the unmodified Mojang block methods."""

import unittest

import numpy as np

from build_everything.survival import inspect_scene


class Snow(unittest.TestCase):
    def test_snow_layer_and_full_block_in_air_and_on_stone(self):
        grid = np.zeros((4, 2, 1), dtype=np.uint32)
        grid[0, 1, 0] = 1
        grid[1, 1, 0] = 2
        grid[2, 1, 0] = 1
        grid[2, 0, 0] = 3
        grid[3, 1, 0] = 2
        grid[3, 0, 0] = 3
        palette = [
            "minecraft:air",
            "minecraft:snow[layers=1]",
            "minecraft:snow_block",
            "minecraft:stone",
        ]
        report = inspect_scene((grid, palette, (0, 80, 0)), site="air")
        self.assertTrue(report["vanilla_checked"], report)
        by_position = {row["position"]: row for row in report["issues"]}
        self.assertEqual(set(by_position), {(0, 81, 0), (2, 81, 0)}, report)

        floating = by_position[(0, 81, 0)]
        self.assertEqual(floating["verdict"], "违规")
        self.assertEqual(floating["rule"], "support")
        self.assertEqual(
            floating["neighbor"], {"position": (0, 80, 0), "block": "minecraft:air"}
        )
        self.assertEqual(
            floating["detail"], {"state_after_neighbor_update": "minecraft:air"}
        )

        supported = by_position[(2, 81, 0)]
        self.assertEqual(supported["verdict"], "待查")
        self.assertEqual(supported["rule"], "snow_light")
        self.assertEqual(report["counts"], {"invalid": 1, "unknown": 1, "reachable": 4})
