import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from build_everything import observer as observer_module
from build_everything.observer import Observer, Pose
from build_everything.project import build
from build_everything.verify import audit, digest


def room(directory):
    root = Path(directory)
    script = root / "room.py"
    script.write_text("""from build_everything import Scene
def build():
    scene = Scene("Camera fixture")
    scene.box((101, 53, -7), (107, 58, 0), "stone_bricks")
    scene.box((102, 54, -6), (106, 57, -1), "air")
    scene.box((102, 53, -6), (106, 53, -1), "spruce_planks")
    scene.box((103, 55, -7), (105, 56, -7), "gold_block")
    return scene
""")
    result = root / "verified"
    build(script, result, size=32, site="air")
    return result / "scene.litematic"


class ObserverTest(unittest.TestCase):
    def test_poses(self):
        self.assertEqual(Pose.parse((7, 60, -2, -45, 20, 90)).yaw, 315)
        for bad in (
            [1, 2, 3],
            [True, 2, 3, 0, 30, 70],
            [1, 2, 3, 0, 91, 70],
            [1, 2, 3, 0, 30, 5],
            [float("inf"), 2, 3, 0, 30, 70],
        ):
            with self.subTest(pose=bad), self.assertRaises(ValueError):
                Pose.parse(bad)

    def test_read_only_perspective_through_solid_wall(self):
        with TemporaryDirectory() as directory:
            source = room(directory)
            original = source.read_bytes()
            observer = Observer(source, 128)
            self.assertEqual(observer.scene_sha256, digest(audit(original)))
            self.assertEqual(observer.bounds, ([101, 53, -7], [107, 58, 0]))
            with observer.session() as stream:
                exterior = Pose((104.5, 55.5, 6))
                outside = stream.frame(exterior)
                pixels = stream.raw_frame(exterior)
                crossing = stream.frame(Pose((104.5, 55.5, 0.6)))
                inside = stream.frame(Pose((104.5, 55.5, -1.3)))
                self.assertEqual(outside, stream.frame(exterior))
            self.assertEqual(len({outside, crossing, inside}), 3)
            with Image.open(io.BytesIO(outside)) as image:
                self.assertEqual(image.tobytes(), pixels)
                r, g, b = image.getpixel((64, 64))
                self.assertLess(max(r, g, b) - min(r, g, b), 40)
            with Image.open(io.BytesIO(inside)) as image:
                r, g, b = image.getpixel((64, 64))
                self.assertGreater(r, b + 30)
                self.assertGreater(g, b + 30)
            self.assertEqual(source.read_bytes(), original)

    def test_rejects_a_projection_without_a_verified_receipt(self):
        with TemporaryDirectory() as directory:
            source = room(directory)
            copy = Path(directory) / "unverified" / "scene.litematic"
            copy.parent.mkdir()
            copy.write_bytes(source.read_bytes())
            with self.assertRaises((OSError, ValueError, RuntimeError)):
                Observer(copy, 64)

    def test_observer_rejects_removed_http_options(self):
        for attribute in ("serve", "HTML"):
            with self.subTest(attribute=attribute):
                self.assertFalse(hasattr(observer_module, attribute))
        with TemporaryDirectory() as directory:
            output = Path(directory) / "frame.png"
            command = [
                sys.executable, "-m", "build_everything.observer",
                str(Path(directory) / "scene.litematic"), "--output", str(output),
            ]
            for flag in (["--serve"], ["--port", "0"]):
                with self.subTest(flag=flag):
                    completed = subprocess.run(
                        [*command, *flag], check=False, capture_output=True, text=True, timeout=15
                    )
                    self.assertEqual(completed.returncode, 2, completed.stderr)
                    self.assertIn("unrecognized arguments: " + flag[0], completed.stderr)
                    self.assertFalse(output.exists())

    def test_cli_saves_png_through_wall_without_changing_scene(self):
        with TemporaryDirectory() as directory:
            source = room(directory)
            original = source.read_bytes()
            fingerprint = digest(audit(original))
            for name, z in (("outside", 6), ("crossing", 0.6), ("inside", -1.3)):
                with self.subTest(view=name):
                    output = Path(directory) / f"{name}.png"
                    completed = subprocess.run(
                        [
                            sys.executable, "-m", "build_everything.observer", str(source),
                            "--position", "104.5", "55.5", str(z), "--size", "64",
                            "--output", str(output),
                        ],
                        check=True, capture_output=True, text=True, timeout=60,
                    )
                    metadata = json.loads(completed.stdout)
                    self.assertEqual(metadata["png"], str(output.resolve()))
                    self.assertEqual(metadata["scene_sha256"], fingerprint)
                    self.assertEqual(metadata["pose"], [104.5, 55.5, z, 0, 0, 70])
                    with Image.open(output) as image:
                        self.assertEqual(image.format, "PNG")
                        self.assertEqual(image.size, (64, 64))
                        r, g, b = image.getpixel((32, 32))
                        if name == "outside":
                            self.assertLess(max(r, g, b) - min(r, g, b), 40)
                        elif name == "inside":
                            self.assertGreater(min(r, g), b + 30)
                    self.assertEqual(source.read_bytes(), original)
