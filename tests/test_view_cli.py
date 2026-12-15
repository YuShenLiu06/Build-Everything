"""The public tool menu and the short view command must agree."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import urlopen

from build_everything import __main__ as cli


class ViewCLI(unittest.TestCase):
    def test_info_keeps_modeling_tools_and_points_people_to_the_gpu(self):
        def info(*args):
            with patch.object(sys, "argv", ["build_everything", "info", *args]):
                return cli.main()

        menu = info()
        for name in [
            "put",
            "box",
            "paint",
            "brush",
            "commit",
            "snapshot",
            "get",
            "grid",
            "noise",
            "gradient",
            "surface",
            "random_field",
            "state",
        ]:
            self.assertIn(name, menu["tools"])
            self.assertIn("signature", info(name))
        self.assertIn("view", menu["tools"])
        root = Path(__file__).resolve().parents[1]
        skill = (root / ".agents/skills/build-everything/SKILL.md").read_text(
            encoding="utf-8"
        )
        for tool in menu["tools"]:
            self.assertIn(f"`{tool}`", skill)
        self.assertIn(menu["view"]["command"], skill)
        view = info("view")
        self.assertEqual(menu["view"]["command"], view["command"])
        self.assertIn("view --history out.runs --open", view["command"])
        self.assertIn("Rust", view["description"])
        self.assertIn("WebGL2", view["description"])
        self.assertIn("tools/mac.py", view["native_macos"])
        self.assertIn("--output", view["headless_png"])

    def test_view_opens_only_a_bound_loopback_url(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "history.json").write_text('{"versions":[]}')
            with (
                patch.object(
                    sys,
                    "argv",
                    ["be", "view", "--history", tmp, "--open", "--port", "0"],
                ),
                patch("webbrowser.open_new_tab") as launch,
                patch("build_everything.webgl.ThreadingHTTPServer.serve_forever"),
                patch("builtins.print"),
                self.assertRaises(SystemExit) as exit_status,
            ):
                cli.main()
            self.assertEqual(exit_status.exception.code, 0)
            launch.assert_called_once()
            self.assertRegex(
                launch.call_args.args[0], r"^http://127\.0\.0\.1:[1-9]\d*/$"
            )

    def test_view_cli_serves_webgl_without_opening_browser_by_default(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "history.json").write_text('{"versions":[]}')
            cmd = [
                sys.executable,
                "-m",
                "build_everything",
                "view",
                "--history",
                tmp,
                "--port",
                "0",
            ]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
                try:
                    url = json.loads(proc.stdout.readline())["url"]
                    with urlopen(url + "observer.js", timeout=4) as page:
                        self.assertIn(b"getContext('webgl2'", page.read())
                finally:
                    proc.terminate()
                    proc.wait(timeout=5)
