import json
import hashlib
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from build_everything.project import build, assert_current
from build_everything.survival import SurvivalError


class History(unittest.TestCase):
    def test_repeat_failure_diff_and_retry(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            src = Path(tmp) / "test.py"
            store = Path(tmp) / "out.runs"

            def run(a, b):
                src.write_text(f"""from build_everything import Scene
def build():
 s=Scene()
 s.put((0,0,0),{a!r})
 s.put((2,0,0),{b!r})
 return s
""")
                return build(src, out, site="air", size=64)

            first = run("stone", "oak_log")
            second = run("stone", "oak_log")
            self.assertEqual((first["generation"], second["generation"]), (1, 2))
            self.assertEqual(first["sha256_scene"], second["sha256_scene"])
            self.assertEqual(json.loads((out / "diff.json").read_bytes()), [])
            previous = out.resolve()
            history = (store / "history.json").read_bytes()
            data = (out / "scene.litematic").read_bytes()
            with patch("build_everything.project.render") as spy:
                with self.assertRaises(SurvivalError):
                    run("air", "sand")
                spy.assert_not_called()
            self.assertEqual(history, (store / "history.json").read_bytes())
            self.assertEqual(previous, out.resolve())
            with self.assertRaises(ValueError):
                assert_current(out / "scene.litematic", data)
            third = run("air", "oak_log[axis=x]")
            self.assertEqual(
                (
                    third["generation"],
                    third["diff"]["removed"],
                    third["diff"]["changed"],
                ),
                (3, 1, 1),
            )
            self.assertEqual(len(json.loads((out / "diff.json").read_bytes())), 2)
            for entry in json.loads((store / "history.json").read_bytes())["versions"]:
                payload = (store / entry["run"] / "mesh.bin").read_bytes()
                self.assertEqual(
                    hashlib.sha256(payload).hexdigest(), entry["mesh_sha256"]
                )
