"""A real subprocess and HTTP on 127.0.0.1. No installed Minecraft required."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from build_everything import Scene
from build_everything.bridge import status


@contextmanager
def fixture(mode):
    world = {}

    class TestGDMC(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_PUT(self):
            rows = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            results = []
            for row in rows:
                pos = tuple(row[k] for k in "xyz")
                world[pos] = row
                results.append({"status": 1})
            if mode == "rejected":
                results[0] = {"status": 0, "message": "refused"}
            self.reply(json.dumps(results))

        def do_GET(self):
            if self.path == "/version":
                self.reply("1.20.4" if mode == "version" else "1.21.4")
                return
            query = parse_qs(urlsplit(self.path).query)
            in_box = lambda coord, i: (
                int(query[i][0]) <= coord < int(query[i][0]) + int(query["d" + i][0])
            )
            rows = [
                dict(r)
                for p, r in world.items()
                if all(in_box(v, i) for v, i in zip(p, "xyz"))
            ]
            if mode == "mismatch" and rows:
                rows[0]["id"] = "minecraft:air"
            self.reply(json.dumps(rows))

    with ThreadingHTTPServer(("127.0.0.1", 0), TestGDMC) as srv:
        t = threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True)
        t.start()
        try:
            yield srv.server_port, world
        finally:
            srv.shutdown()
            t.join()


def submit(path, port):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "build_everything",
            "submit",
            str(path),
            "--port",
            str(port),
            "--offset",
            "3",
            "64",
            "-2",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(result.stderr)
    queued = json.loads(result.stdout)
    if queued["phase"] != "queued":
        raise AssertionError(queued)
    for _ in range(300):
        report = status(queued["job"])
        if report["phase"] in ("verified", "failed"):
            return report
        time.sleep(0.05)
    raise TimeoutError(queued)


class Bridge(unittest.TestCase):
    def test_explicit_submit_and_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            s = Scene()
            s.box((-2, 0, 0), (30, 2, 12), "stone")
            s.put((0, 1, 2), "oak_log[axis=x]")
            path = Path(directory) / "scene.litematic"
            s.native.save_to_file(str(path))
            for mode in ("success", "mismatch", "rejected", "version"):
                with self.subTest(mode=mode), fixture(mode) as (port, world):
                    report = submit(path, port)
                    if mode == "success":
                        self.assertEqual(report["phase"], "verified", report)
                        self.assertEqual(report["checked"], 1287)
                        self.assertEqual(world[(3, 65, 0)]["state"], {"axis": "x"})
                    else:
                        self.assertEqual(report["phase"], "failed", report)
                        if mode == "version":
                            self.assertFalse(world)
            s.native.set_block(0, 1, 0, "minecraft:totally_invalid")
            s.native.save_to_file(str(path))
            with (
                fixture("success") as (port, world),
                self.assertRaisesRegex(ValueError, "totally_invalid"),
            ):
                submit(path, port)
            self.assertFalse(world)
