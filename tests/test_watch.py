import json
import select
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from build_everything.project import build


class Watch(unittest.TestCase):
    def test_live_local_viewer(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "view"
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "build_everything",
                    "watch",
                    str(dest),
                    "--port",
                    "0",
                ],
                stdout=subprocess.PIPE,
            )
            try:
                readable, _, _ = select.select([proc.stdout], [], [], 20)
                self.assertTrue(readable, "watch did not emit its local URL")
                url = json.loads(proc.stdout.readline())["url"]
                self.assertTrue(url.startswith("http://127.0.0.1:"))

                def fetch(path):
                    with urllib.request.urlopen(url + path, timeout=20) as response:
                        return response.read()

                self.assertIn(b"Build Everything", fetch(""))
                dest.mkdir()
                (dest / "result.json").write_text('{"run": "forged", "verified": true}')
                (dest / "front.png").write_bytes(b"unvalidated content")
                for name in ("result.json", "front.png"):
                    with (
                        self.subTest(name=name),
                        self.assertRaises(urllib.error.HTTPError),
                    ):
                        fetch(name)
                (dest / "result.json").unlink()
                (dest / "front.png").unlink()
                dest.rmdir()
                for size in (144, 196):
                    built = build("examples/minimal.py", dest, size=size, site="air")
                    self.assertEqual(
                        json.loads(fetch("result.json"))["run"], built["run"]
                    )
                    for key in built["views"]:
                        self.assertEqual(
                            fetch(key + ".png"), (dest / (key + ".png")).read_bytes()
                        )
                rejected = Path(folder) / "rejected.py"
                rejected.write_text(
                    "from build_everything import Scene\n"
                    "def build():\n"
                    "    scene = Scene()\n"
                    "    scene.put((3, 2, 1), 'sand')\n"
                    "    return scene\n"
                )
                previous_image = fetch("front.png")
                with patch("build_everything.project.render") as render_spy:
                    with self.assertRaisesRegex(ValueError, "survival"):
                        build(rejected, dest, size=196, site="air")
                    render_spy.assert_not_called()
                self.assertEqual(json.loads(fetch("result.json"))["run"], built["run"])
                self.assertEqual(fetch("front.png"), previous_image)
                (dest / "front.png").write_bytes(previous_image + b"changed")
                with self.assertRaises(urllib.error.HTTPError):
                    fetch("front.png")
                with self.assertRaises(urllib.error.HTTPError):
                    fetch("scene.litematic")
            finally:
                proc.terminate()
                proc.wait(timeout=20)
                proc.stdout.close()
