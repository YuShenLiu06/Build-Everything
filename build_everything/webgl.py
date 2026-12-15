"""Serve one verified scene to a GPU-resident WebGL2 observer on loopback."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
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


def serve(mesh, metadata, port):
    asset_data = {
        "/": ("text/html; charset=utf-8", (ASSETS / "observer.html").read_bytes()),
        "/observer.js": (
            "text/javascript; charset=utf-8",
            (ASSETS / "observer.js").read_bytes(),
        ),
        "/mesh.bin": ("application/octet-stream", mesh),
        "/meta": ("application/json", json.dumps(metadata).encode()),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return self.send_error(403)
            asset = asset_data.get(urlsplit(self.path).path)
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
        server.serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="Verified scene.litematic with build receipt")
    parser.add_argument("--port", type=int, default=8756)
    parser.add_argument("--position", type=float, nargs=3, metavar=("X", "Y", "Z"))
    parser.add_argument("--yaw", type=float, default=0)
    parser.add_argument("--pitch", type=float)
    parser.add_argument("--fov", type=float, default=70)
    parser.add_argument("--observatory-views", action="store_true",
                        help="Enable the example observatory's 1–5 camera presets")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("Port must be 0..65535")
    try:
        mesh, metadata = webgl_data(args.scene, args.position, args.yaw, args.pitch, args.fov)
        if args.observatory_views:
            metadata["shortcuts"] = OBSERVATORY_VIEWS
            if args.position is None:
                metadata["pose"] = OBSERVATORY_VIEWS["1"]
        serve(mesh, metadata, args.port)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        report = getattr(exc, "report", None)
        if report is not None:
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
            return 1
        parser.exit(1, f"webgl: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
