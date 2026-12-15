import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from build_everything.verify import audit, digest
from build_everything.webgl import History, webgl_data

from test_observer import room


class WebGLObserverTest(unittest.TestCase):
    def test_unreceipted_scene_is_rejected(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "scene.litematic"
            source.write_bytes(b"unverified bytes")
            with self.assertRaisesRegex(ValueError, "receipt"):
                webgl_data(source)

    def test_history_requires_an_indexed_verified_mesh(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / "run-existing"
            run.mkdir()
            mesh = run / "mesh.bin"
            valid = b"verified test bytes"
            mesh.write_bytes(valid)
            (root / "history.json").write_text(json.dumps({
                "versions": [{"run": run.name, "mesh_sha256": hashlib.sha256(valid).hexdigest()}],
            }))
            history = History(root)
            self.assertEqual(history.mesh(run.name), valid)
            with self.assertRaises(FileNotFoundError):
                history.mesh("run-missing")
            mesh.write_bytes(b"incorrect")
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                history.mesh(run.name)

    def test_read_only_gpu_mesh_and_assets(self):
        with TemporaryDirectory() as directory:
            source = room(directory)
            original = source.read_bytes()
            command = [
                sys.executable, "-m", "build_everything.webgl", str(source),
                "--port", "0", "--observatory-views",
            ]
            with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as server:
                try:
                    startup = json.loads(server.stdout.readline())
                    base = startup["url"]
                    self.assertTrue(base.startswith("http://127.0.0.1:"))
                    self.assertEqual(startup["scene_sha256"], digest(audit(original)))
                    with urlopen(base + "?metrics=1", timeout=5) as response:
                        page = response.read()
                        self.assertIn(b"<canvas ", page)
                        self.assertIn(b'<output ', page)
                    with urlopen(base + "observer.js", timeout=5) as response:
                        script = response.read()
                        self.assertIn(b"getContext('webgl2'", script)
                        self.assertIn(b"gl.STATIC_DRAW", script)
                    with urlopen(base + "mesh.bin", timeout=5) as response:
                        mesh = response.read()
                    vertices, triangles, width, height, size, cameras = struct.unpack_from("<6I", mesh)
                    self.assertEqual(triangles, startup["triangles"])
                    self.assertEqual((size, cameras), (0, 0))
                    self.assertEqual(len(mesh), 24 + 44 * vertices + 12 * triangles + 4 * width * height)
                    with urlopen(base + "meta", timeout=5) as response:
                        metadata = json.load(response)
                    self.assertEqual(metadata["pose"], metadata["shortcuts"]["1"])
                    self.assertEqual(len(metadata["shortcuts"]), 5)
                    for request in (
                        Request(base + "mesh.bin", headers={"Host": "invalid.test"}),
                        Request(base + "frame", method="POST"),
                    ):
                        with self.assertRaises(HTTPError) as failure:
                            urlopen(request, timeout=5)
                        self.assertIn(failure.exception.code, (403, 501))
                        failure.exception.close()
                finally:
                    server.terminate()
            self.assertEqual(source.read_bytes(), original)
