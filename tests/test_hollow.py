import unittest

from build_everything import Scene
from build_everything.hollow import hollow, plan, snow_check
from build_everything.survival import inspect_scene


class HollowTest(unittest.TestCase):
    def test_retains_external_and_sealed_interior_surfaces(self):
        scene = Scene("Synthetic shell")
        scene.box((0, 0, 0), (12, 12, 12), "stone")
        scene.put((4, 4, 4), "air")
        scene.put((4, 4, 3), "glass")
        scene.put((8, 6, 8), "ochre_froglight")
        source = scene.commit(site="air")
        protect = [(10, 10, 10, 10, 10, 10)]
        edit, estimate = plan(source, region=(1, 1, 1, 12, 12, 12), protect=protect)
        self.assertGreater(estimate["net_saved"], 200)
        for p, state in {
            (0, 6, 6): "stone",
            (1, 6, 6): "stone",
            (12, 6, 6): "stone",
            (5, 5, 5): "stone",  # Diagonal to the sealed void.
            (4, 4, 3): "glass",
            (4, 4, 4): "air",
            (6, 6, 6): "air",
            (8, 6, 8): "ochre_froglight",
            (8, 5, 8): "stone",
            (10, 10, 10): "stone",
            (9, 9, 9): "stone",
        }.items():
            self.assertEqual(edit.get(p).partition("[")[0], "minecraft:" + state)
        _, thicker = plan(source, thickness=2)
        _, thinner = plan(source, thickness=1)
        self.assertLess(thicker["removed"], thinner["removed"])

    def test_snow_policy_is_separate_from_survival(self):
        scene = Scene("Synthetic snow")
        scene.box((0, 0, 0), (6, 6, 6), "andesite")
        scene.box((3, 7, 3), (3, 8, 3), "snow_block")
        scene.put((3, 10, 3), "snow_block")
        source = scene.commit(site="air")
        _, bare = plan(source)
        self.assertEqual(bare["snow_after"]["missing_support"], 1)
        self.assertEqual(bare["snow_after"]["missing_stone"], 2)
        final, report = hollow(source, snow_foundation=True)
        self.assertEqual(report["snow_after"]["missing_stone"], 0)
        self.assertEqual(report["snow_after"]["snow_blocks"], 3)
        self.assertEqual(report["snow_after"]["runs"], 2)
        self.assertEqual(report["snow_after"]["columns"], 1)
        self.assertEqual(report["snow_foundation"]["placed_stone"], 2)
        self.assertEqual(report["snow_foundation"]["previously_air"], 1)
        self.assertEqual(
            report["net_saved"], source.report["blocks"] - final.report["blocks"]
        )
        self.assertEqual(source.edit().get((3, 9, 3)), "minecraft:air")
        with self.assertRaisesRegex(ValueError, r"\(3, 6, 3\).+outside"):
            hollow(source, snow_foundation=True, protect=[(3, 6, 3, 3, 6, 3)])

    def test_thin_snow_has_distinct_vanilla_support(self):
        scene = Scene("Thin snow diagnosis")
        scene.put((0, 0, 0), "stone")
        scene.put((1, 1, 0), "snow[layers=1]")
        scene.put((2, 1, 0), "snow_block")
        scene.put((0, 1, 0), "snow[layers=2]")
        summary = snow_check(scene.snapshot())[2]
        self.assertEqual(summary["snow_blocks"], 3)
        self.assertEqual(summary["missing_support"], 2)
        report = inspect_scene(scene.snapshot(), site="air")
        issues = {(tuple(i["position"]), i["rule"]) for i in report["issues"]}
        self.assertIn(((1, 1, 0), "support"), issues)
        self.assertNotIn(((2, 1, 0), "support"), issues)
        self.assertNotIn(((0, 1, 0), "support"), issues)
        self.assertTrue(report["vanilla_checked"])
