"""Serve one verified scene to a GPU-resident WebGL2 observer on loopback."""

import argparse
import hashlib
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .observer import Pose
from .project import load_verified
from .registry import VERSION
from .render import mesh_payload, prepare

ASSETS = Path(__file__).with_name("web")
OBSERVATORY_VIEWS = {
    "1": (36, 80, 75, -24, -19, 67),
    "2": (7, 62, 30, 0, 17, 72),
    "3": (7.5, 59.4, 10.5, 0, 13, 78),
    "4": (14.5, 65.62, 3.5, 276.34, -22.116, 70),
    "5": (-0.5, 62.62, 4.5, 18.435, -50.134, 69),
}


def webgl_data(path, position=None, yaw=0, pitch=None, fov=70):
    scene = load_verified(path)
    cells, _, origin = scene.snapshot()
    high = [origin[i] + cells.shape[i] - 1 for i in range(3)]
    if position is None:
        position = (
            (origin[0] + high[0] + 1) / 2,
            high[1] + 3,
            high[2] + max(8, cells.shape[2] / 5),
        )
        if pitch is None:
            pitch = -12
    pose = Pose.parse((*position, yaw, 0 if pitch is None else pitch, fov))
    _, jar = prepare()
    mesh, triangles = mesh_payload(scene, jar, 0)
    return mesh, {
        "version": VERSION,
        "scene_sha256": scene.fingerprint,
        "bounds": [origin, high],
        "triangles": triangles,
        "pose": pose.values(),
    }


class History:
    """Read an atomically published, verified mesh index from one run store."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    def index(self):
        data = (self.root / "history.json").read_bytes()
        index = json.loads(data)
        versions = index.get("versions") if isinstance(index, dict) else None
        if not isinstance(versions, list) or any(not isinstance(item, dict) for item in versions):
            raise ValueError("Invalid versions in history index")
        return data, versions

    def artifact(self, name, filename):
        if not re.fullmatch(r"run-[a-zA-Z0-9_-]+", name) or filename not in ("mesh.bin", "diff.json"):
            raise FileNotFoundError(name)
        _, versions = self.index()
        version = next((entry for entry in versions if entry.get("run") == name), None)
        if version is None:
            raise FileNotFoundError(name)
        path = self.root / name / filename
        if path.resolve() != path:
            raise ValueError("Version artifact must be a file inside its run")
        data = path.read_bytes()
        if filename == "mesh.bin" and hashlib.sha256(data).hexdigest() != version.get("mesh_sha256"):
            raise ValueError("Version mesh fingerprint mismatch")
        return data

    def mesh(self, name):
        return self.artifact(name, "mesh.bin")

    def metadata(self, position, yaw, pitch, fov):
        _, versions = self.index()
        latest = versions[-1] if versions else {}
        focus = latest.get("focus") or (0, 72, 0)
        if position is None:
            position = (focus[0], focus[1] + 16, focus[2] + 32)
            if pitch is None:
                pitch = -22
        pose = Pose.parse((*position, yaw, 0 if pitch is None else pitch, fov))
        return {
            "live": True, "version": VERSION, "pose": pose.values(),
            "scene_sha256": latest.get("sha256_scene"),
            "triangles": latest.get("triangles"),
        }


def serve(mesh, metadata, port, history=None, *, open_browser=False):
    asset_data = {
        "/": ("text/html; charset=utf-8", (ASSETS / "observer.html").read_bytes()),
        "/observer.js": (
            "text/javascript; charset=utf-8",
            (ASSETS / "observer.js").read_bytes(),
        ),
        "/meta": ("application/json", json.dumps(metadata).encode()),
    }

    if mesh is not None:
        asset_data["/mesh.bin"] = ("application/octet-stream", mesh)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return self.send_error(403)
            path = urlsplit(self.path).path
            asset = asset_data.get(path)
            if history is not None:
                try:
                    if path == "/history":
                        asset = "application/json", history.index()[0]
                    else:
                        match = re.fullmatch(r"/versions/(run-[a-zA-Z0-9_-]+)/(mesh\.bin|diff\.json)", path)
                        if match:
                            content_type = "application/json" if match[2] == "diff.json" else "application/octet-stream"
                            asset = content_type, history.artifact(match[1], match[2])
                except FileNotFoundError:
                    return self.send_error(404)
                except (OSError, ValueError):
                    return self.send_error(503, "Version is not available or failed its integrity check")
            if asset is None:
                return self.send_error(404)
            content_type, body = asset
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(json.dumps({"url": url, **metadata}), flush=True)
        if open_browser:
            import webbrowser

            webbrowser.open_new_tab(url)
        server.serve_forever()


def add_arguments(parser):
    parser.add_argument("--open", dest="open_browser", action="store_true",
                        help="Open the GPU viewer in the default browser")
    parser.add_argument("scene", nargs="?", type=Path, help="Verified scene.litematic with build receipt")
    parser.add_argument("--history", type=Path, help="Follow the verified history of an out.runs directory")
    parser.add_argument("--port", type=int, default=8756)
    parser.add_argument("--position", type=float, nargs=3, metavar=("X", "Y", "Z"))
    parser.add_argument("--yaw", type=float, default=0)
    parser.add_argument("--pitch", type=float)
    parser.add_argument("--fov", type=float, default=70)
    parser.add_argument("--observatory-views", action="store_true",
                        help="Enable the example observatory's 1–5 camera presets")


def launch(parser, args):
    if (args.scene is None) == (args.history is None):
        parser.error("Provide either a verified scene or --history")
    if not 0 <= args.port <= 65535:
        parser.error("Port must be 0..65535")
    try:
        history = History(args.history) if args.history is not None else None
        if history is not None:
            mesh, metadata = None, history.metadata(args.position, args.yaw, args.pitch, args.fov)
        else:
            mesh, metadata = webgl_data(args.scene, args.position, args.yaw, args.pitch, args.fov)
        if args.observatory_views:
            metadata["shortcuts"] = OBSERVATORY_VIEWS
            if args.position is None:
                metadata["pose"] = OBSERVATORY_VIEWS["1"]
        serve(mesh, metadata, args.port, history, open_browser=args.open_browser)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        report = getattr(exc, "report", None)
        if report is not None:
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
            return 1
        parser.exit(1, f"webgl: {exc}\n")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    return launch(parser, parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
