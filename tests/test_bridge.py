"""Exercise real loopback HTTP while mocking the adapter world and external gates."""

import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import product
from pathlib import Path
from types import ModuleType
from unittest.mock import ANY, Mock, patch
from urllib.parse import parse_qs, urlsplit

from build_everything import Scene, bridge


@contextmanager
def fixture(mode):
    world = {}
    calls = []

    class Adapter(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, value):
            data = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            calls.append(self.path)
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            low = tuple(v - 3 for v in data["low"])
            high = tuple(v + 3 for v in data["high"])
            region = list(product(*(range(a, b + 1) for a, b in zip(low, high))))
            if mode in ("occupied_margin", "unloaded"):
                if mode == "occupied_margin":
                    world[low] = "minecraft:glass"
                    diagnostic = {
                        "rule": "occupied_target",
                        "samples": [{"position": low, "actual": world[low]}],
                    }
                else:
                    diagnostic = {"rule": "unloaded_chunk", "chunk": [0, 0]}
                self.reply({"phase": "blocked", "written": 0, "diagnostic": diagnostic})
                return
            for x, y, z, state in data["cells"]:
                world[(x, y, z)] = state
            if mode == "displaced":
                world[low] = "minecraft:stone"
            if mode == "partial":
                self.reply({"phase": "failed", "written": 1})
                return
            self.reply(
                {
                    "phase": "placed",
                    "written": len(data["cells"]),
                    "inspected": len(region),
                    "settled_ticks": 40,
                }
            )

        def do_GET(self):
            calls.append(self.path.split("?")[0])
            if self.path == "/version":
                self.reply(
                    {
                        "minecraft": "1.20.2" if mode == "version" else "1.20.1",
                        "protocol": 2,
                        "padding": 3,
                    }
                )
                return
            query = parse_qs(urlsplit(self.path).query)
            ranges = []
            for axis in "xyz":
                start = int(query[axis][0])
                ranges.append(range(start, start + int(query["d" + axis][0])))
            rows = [(*p, world.get(p, "minecraft:air")) for p in product(*ranges)]
            if mode == "missing":
                rows.pop()
            self.reply(rows)

    with ThreadingHTTPServer(("127.0.0.1", 0), Adapter) as server:
        thread = threading.Thread(
            target=server.serve_forever, args=(0.05,), daemon=True
        )
        thread.start()
        try:
            yield server.server_port, world, calls
        finally:
            server.shutdown()
            thread.join()


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scene = Scene()
        scene.box((0, 0, 0), (30, 2, 12), "stone")
        scene.put((2, 1, 2), "oak_log[axis=x]")
        cls.verified = scene.commit(site="air")

    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        out = directory / "out"
        out.mkdir()
        (directory / "out.runs").mkdir()
        (directory / "out.runs" / ".lock").touch()
        self.path = out / "scene.litematic"
        self.verified.export(self.path)
        self.enterContext(patch.object(bridge, "JOBS", directory / ".jobs"))
        self.spawn = self.enterContext(patch.object(bridge.subprocess, "Popen"))
        project = ModuleType("build_everything.project")
        self.current = project.assert_current = Mock()
        survival = ModuleType("build_everything.survival")
        self.require = survival.require = Mock()
        self.enterContext(
            patch.dict(
                "sys.modules",
                {
                    "build_everything.project": project,
                    "build_everything.survival": survival,
                },
            )
        )

    def submit(self, port):
        queued = bridge.enqueue(self.path, port, (3, 64, -2))
        self.assertEqual(queued["phase"], "queued")
        self.spawn.assert_called()
        self.require.assert_called_with(ANY, site="air")
        return queued

    def test_explicit_submit_and_full_world_readback(self):
        with fixture("success") as (port, world, calls):
            queued = self.submit(port)
            self.assertFalse(world)
            self.assertEqual(bridge.worker(queued["job"]), 0)
            report = bridge.status(queued["job"])
            self.assertEqual(report["phase"], "verified", report)
            self.assertEqual(report["checked"], 1209)
            self.assertEqual(report["checked_cells"], 37 * 9 * 19)
            self.assertEqual(report["inspected"], report["checked_cells"])
            self.assertEqual(report["settled_ticks"], 40)
            self.assertEqual(world[(5, 65, 0)], "minecraft:oak_log[axis=x]")
            self.assertEqual(calls, ["/version", "/place", "/blocks", "/blocks"])
            self.assertEqual(self.require.call_count, 2)
            self.assertEqual(self.current.call_count, 3)

    def test_preflight_rejects_version_occupied_margin_and_unloaded_chunk(self):
        for mode in ("version", "occupied_margin", "unloaded"):
            with self.subTest(mode=mode), fixture(mode) as (port, world, calls):
                queued = self.submit(port)
                self.assertEqual(bridge.worker(queued["job"]), 1)
                report = bridge.status(queued["job"])
                self.assertEqual(report["phase"], "failed", report)
                self.assertFalse(report["partial_write_possible"], report)
                self.assertNotIn("/blocks", calls)
                if mode == "occupied_margin":
                    self.assertEqual(list(world.values()), ["minecraft:glass"])
                    diag = report["diagnostic"]["server"]["diagnostic"]
                    self.assertEqual(diag["rule"], "occupied_target")
                    self.assertEqual(diag["samples"][0]["position"], [0, 61, -5])
                else:
                    self.assertFalse(world)

    def test_partial_writes_displaced_air_and_missing_data_are_failures(self):
        for mode in ("partial", "displaced", "missing"):
            with self.subTest(mode=mode), fixture(mode) as (port, world, _):
                queued = self.submit(port)
                self.assertEqual(bridge.worker(queued["job"]), 1)
                report = bridge.status(queued["job"])
                self.assertEqual(report["phase"], "failed", report)
                self.assertTrue(report["partial_write_possible"], report)
                self.assertTrue(world)
                if mode == "displaced":
                    self.assertEqual(report["diagnostic"]["mismatches"], 1)
                    self.assertEqual(
                        report["diagnostic"]["issues"][0]["expected"], "minecraft:air"
                    )

    def test_stale_source_and_survival_failure_cannot_contact_adapter(self):
        with fixture("success") as (port, world, calls):
            queued = self.submit(port)
            self.current.side_effect = ValueError("new build rejected prior output")
            self.assertEqual(bridge.worker(queued["job"]), 1)
            self.assertFalse(bridge.status(queued["job"])["partial_write_possible"])
            self.current.side_effect = None
            self.require.side_effect = bridge.BridgeError(
                "illegal survival state", rule="fixture"
            )
            with self.assertRaisesRegex(bridge.BridgeError, "illegal survival state"):
                bridge.enqueue(self.path, port, (3, 64, -2))
            self.assertFalse(calls)
            self.assertFalse(world)
