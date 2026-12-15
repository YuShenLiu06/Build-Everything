import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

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
                outside = stream.frame(Pose((104.5, 55.5, 6)))
                crossing = stream.frame(Pose((104.5, 55.5, 0.6)))
                inside = stream.frame(Pose((104.5, 55.5, -1.3)))
                self.assertEqual(outside, stream.frame(Pose((104.5, 55.5, 6))))
            self.assertEqual(len({outside, crossing, inside}), 3)
            with Image.open(io.BytesIO(outside)) as image:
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

    def test_loopback_accepts_only_pose(self):
        with TemporaryDirectory() as directory:
            source = room(directory)
            mandatory = [
                sys.executable, "-m", "build_everything.observer", str(source), "--size", "64"
            ]
            original = source.read_bytes()
            with subprocess.Popen(
                [*mandatory, "--serve", "--port", "0"], stdout=subprocess.PIPE, text=True
            ) as server:
                try:
                    meta = json.loads(server.stdout.readline())
                    url = meta["url"]
                    self.assertTrue(url.startswith("http://127.0.0.1:"))
                    with urlopen(url, timeout=5) as response:
                        self.assertIn(b"requestPointerLock", response.read())
                    with urlopen(url + "meta", timeout=5) as response:
                        startup = json.load(response)
                        self.assertEqual(startup["pose"], meta["pose"])
                        self.assertEqual(startup["scene_sha256"], digest(audit(original)))
                    position = b"[104.5,55.5,6,0,0,70]"
                    headers = {
                        "Content-Type": "application/json",
                        "Accept": "application/octet-stream",
                    }
                    with urlopen(Request(url + "frame", position, headers), timeout=5) as response:
                        self.assertEqual(response.headers.get_content_type(), "application/octet-stream")
                        pixels = response.read()
                    with urlopen(Request(url + "frame", position,
                                 {"Content-Type": "application/json"}), timeout=5) as response:
                        with Image.open(io.BytesIO(response.read())) as image:
                            self.assertEqual(image.tobytes(), pixels)
                    for endpoint, payload, origin, expected in (
                        ("frame", b"[104.5,55.5,6,0,0,70]", None, 200),
                        ("frame", b"[0,0,0,0,999,70]", None, 400),
                        ("frame", b"[104.5,55.5,6,0,0,70]", "http://example.com", 403),
                        ("blocks", b"[]", None, 404),
                    ):
                        request = Request(url + endpoint, payload)
                        request.add_header("Content-Type", "application/json")
                        if origin:
                            request.add_header("Origin", origin)
                        if expected == 200:
                            with urlopen(request, timeout=5) as response:
                                self.assertEqual(response.headers.get_content_type(), "image/png")
                                self.assertEqual(response.read(8), b"\x89PNG\r\n\x1a\n")
                        else:
                            with self.assertRaises(HTTPError) as failure:
                                urlopen(request, timeout=5)
                            self.assertEqual(failure.exception.code, expected)
                            failure.exception.close()
                finally:
                    server.terminate()
            output = Path(directory) / "inside.png"
            completed = subprocess.run(
                [*mandatory, "--position", "104.5", "55.5", "-1.3", "--output", str(output)],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(json.loads(completed.stdout)["png"], str(output.resolve()))
            with Image.open(output) as image:
                self.assertEqual(image.size, (64, 64))
            self.assertEqual(source.read_bytes(), original)
