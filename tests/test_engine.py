import gzip
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import nbtlib as nbt
import numpy as np
from PIL import Image

from build_everything import Scene, gradient, noise, random_field, state, surface
from build_everything.project import build
from build_everything.registry import BLOCKS
from build_everything.render import VIEWS
from build_everything.survival import category
from build_everything.vanilla import CATALOG
from build_everything.verify import audit, digest


class Engine(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(
            (len(BLOCKS), sum(len(b[1]) for b in BLOCKS.values())), (1003, 24135)
        )
        self.assertEqual(state("oak_log"), "minecraft:oak_log[axis=y]")
        self.assertEqual(state("oak_log[axis=x]"), "minecraft:oak_log[axis=x]")
        self.assertEqual(state("grass"), "minecraft:grass")
        for later_block in ("short_grass", "tuff_bricks", "chiseled_tuff"):
            with (
                self.subTest(block=later_block),
                self.assertRaisesRegex(ValueError, "unknown ID"),
            ):
                state(later_block)
        for name, (keys, rows, _) in BLOCKS.items():
            for row in rows:
                raw = name + (
                    "[" + ",".join(f"{k}={v}" for k, v in zip(keys, row)) + "]"
                    if keys
                    else ""
                )
                self.assertEqual(state(raw), raw)

    def test_input_errors(self):
        s = Scene()
        for bad in (
            "stoon",
            "oak_log[face=x]",
            "oak_log[axis=t]",
            "oak_log[axis=x,axis=z]",
            False,
            37,
            None,
        ):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(
                    (TypeError, ValueError), r"Java 1.20.1 at \(3, 4, 5\)"
                ),
            ):
                s.put((3, 4, 5), bad)
        for pos in [(False, 3, 4), (1.0, 4, 5), (3, 4)]:
            with self.assertRaises(TypeError):
                s.put(pos, "stone")
        with self.assertRaises(TypeError):
            s.paint([[1.5, 2, 3]], "stone")
        with self.assertRaises(ValueError):
            s.paint([[1, 2, 3]], ["stone"], [1])
        with self.assertRaises(TypeError):
            s.brush((0, 0, 0), np.ones((3, 3, 3)), "stone")

    def test_masks(self):
        s = Scene()
        mask = surface(np.ones((3, 3, 3), dtype=bool))
        s.brush(
            (-1, -1, -1),
            mask,
            ["stone", "gold_block"],
            gradient(np.arange(3)[:, None, None], [2]),
        )
        self.assertEqual(np.count_nonzero(s.snapshot()[0]), 26)
        self.assertEqual(s.get((1, 0, 0)), "minecraft:gold_block")
        self.assertEqual(s.get((0, 0, 0)), "minecraft:air")
        self.assertEqual(s.get((100, 0, 0)), "minecraft:air")
        self.assertEqual(np.count_nonzero(s.snapshot()[0][2, :, :]), 9)

    def test_fields(self):
        x = np.arange(-5, 15)
        a = noise(x, 1, 3, (7, 4, 5), seed=7, octaves=2)
        np.testing.assert_array_equal(a, noise(x, 1, 3, (7, 4, 5), seed=7, octaves=2))
        self.assertFalse(np.array_equal(a, noise(x, 1, 3, seed=8)))
        self.assertLess(abs(noise(0.99999, 2, 2) - noise(1.0, 2, 2)), 0.0001)
        self.assertEqual(random_field(3, 1, 2, 5), random_field(3, 1, 2, 5))

    def test_build_and_rollback(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder) / "current"
            info = build("examples/minimal.py", dest, size=192, site="air")
            self.assertEqual(info["blocks"], 17)
            self.assertEqual(list(info["views"]), ["front", "right", "top", "angle"])
            for name in info["views"]:
                with Image.open(dest / (name + ".png")) as im:
                    self.assertEqual(im.size, (192, 192))
                    self.assertGreater(
                        len(set(im.crop((0, 96, 192, 97)).get_flattened_data())), 2
                    )
            data = (dest / "scene.litematic").read_bytes()
            snapshot = audit(data)
            self.assertEqual(digest(snapshot), info["sha256_scene"])
            cellmap, palette, _ = snapshot
            self.assertIn("facing=west", palette[cellmap[3, 1, 1]])
            root = nbt.File.parse(io.BytesIO(gzip.decompress(data)))
            self.assertEqual(root["MinecraftDataVersion"], 3465)
            root["MinecraftDataVersion"] = nbt.Int(4189)
            wrong_version = io.BytesIO()
            root.write(wrong_version)
            with self.assertRaisesRegex(ValueError, "MinecraftDataVersion 3465"):
                audit(gzip.compress(wrong_version.getvalue()))
            root["MinecraftDataVersion"] = nbt.Int(3465)
            root["Regions"]["Main"]["BlockStatePalette"][1]["Name"] = nbt.String(
                "minecraft:stoon"
            )
            wrong = io.BytesIO()
            root.write(wrong)
            with self.assertRaisesRegex(ValueError, "stoon"):
                audit(gzip.compress(wrong.getvalue()))
            old = dest.resolve()
            script = Path(folder) / "broken.py"
            script.write_text(
                Path("examples/minimal.py").read_text().replace('"stone"', '"stoon"')
            )
            with self.assertRaisesRegex(ValueError, "stoon"):
                build(script, dest, size=192, site="air")
            self.assertEqual(dest.resolve(), old)
            self.assertEqual((dest / "scene.litematic").read_bytes(), data)
            new = build(
                "examples/minimal.py",
                dest,
                views={"left": VIEWS["left"], "study": (28, 35, 1.1)},
                clip=(0, 0, -1, 2, 1, 1),
                size=192,
                site="air",
            )
            self.assertNotEqual(dest.resolve(), old)
            self.assertEqual(info["sha256_scene"], new["sha256_scene"])
            self.assertTrue((old / "angle.png").is_file())
            self.assertTrue((dest / "study.png").is_file())

    def test_strict_arrays(self):
        s = Scene()
        for pos, idx in (
            ([(True, 0, 0), (3, 4, 5)], [0, 1]),
            ([(1, 0, 0), (3, 4, 5)], [False, 1]),
        ):
            with self.assertRaises(TypeError):
                s.paint(pos, ["stone", "water"], idx)
        with self.assertRaises(ValueError):
            s.brush((0, 0, 0), np.zeros((2, 2, 2), dtype=bool), "stoon")

    def test_empty_and_varints(self):
        from build_everything.render import render
        from build_everything.verify import verify_sponge

        with TemporaryDirectory() as dst:
            s = Scene()
            empty = s.commit(site="air")
            self.assertEqual(render(empty, dst, views={"empty": (0, 0, 1)}, size=64), 0)
            with self.assertRaises(ValueError):
                render(empty, dst, views={"wrong": (0, 0, 1e-100)})
            full_blocks = [
                key
                for key, entry in CATALOG.items()
                if entry[1] == "Block" and category(key) == "candidate"
            ]
            self.assertGreater(len(full_blocks), 128)
            s.paint(
                [(i - 80, 0, 3) for i in range(len(full_blocks))],
                full_blocks,
                list(range(len(full_blocks))),
            )
            verified = s.commit(site="air")
            path = Path(dst) / "many.schem"
            verified.export(path)
            data = nbt.load(path)["Schematic"]["Blocks"]["Data"]
            self.assertTrue(any(byte < 0 for byte in data))
            verify_sponge(path, verified.snapshot())
