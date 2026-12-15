"""Loopback or headless, read-only perspective frames from the native renderer."""

import argparse
import io
import json
import math
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile
import threading
import time

from PIL import Image

from .registry import VERSION
from .render import mesh_payload, prepare
from .verify import digest


@dataclass(frozen=True)
class Pose:
    position: tuple
    yaw: float = 0
    pitch: float = 0
    fov: float = 70

    @classmethod
    def parse(cls, values):
        if not isinstance(values, (list, tuple)) or len(values) != 6:
            raise ValueError("Expected [x, y, z, yaw, pitch, fov]")
        if any(
            type(v) not in (int, float) or abs(v) > 3e7 or not math.isfinite(v)
            for v in values
        ):
            raise ValueError("Pose requires six finite numbers within ±30,000,000")
        x, y, z, yaw, pitch, fov = values
        if not -90 <= pitch <= 90 or not 15 <= fov <= 130:
            raise ValueError("Pitch must be −90..90° and FOV must be 15..130°")
        return cls((x, y, z), yaw % 360, pitch, fov)

    def values(self):
        return (*self.position, self.yaw, self.pitch, self.fov)


class Observer:
    def __init__(self, path, size):
        if type(size) is not int or not 32 <= size <= 1600:
            raise ValueError("Observer size must be an integer between 32 and 1600")
        from .project import load_verified

        self.size = size
        scene = load_verified(Path(path))
        snapshot = scene.snapshot()
        ids, _, origin = snapshot
        self.scene_sha256 = digest(snapshot)
        self.bounds = (list(origin), [origin[i] + ids.shape[i] - 1 for i in range(3)])
        self.initial_pose = Pose(
            (
                (self.bounds[0][0] + self.bounds[1][0] + 1) / 2,
                self.bounds[1][1] + 3,
                self.bounds[1][2] + max(8, ids.shape[2] / 5),
            ),
            pitch=-12,
        )
        self.executable, jar = prepare()
        self.mesh, self.triangles = mesh_payload(scene, jar, size)

    @contextmanager
    def session(self):
        with subprocess.Popen(
            [self.executable, "--observe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as process:
            try:
                process.stdin.write(self.mesh)
                process.stdin.flush()
                yield PerspectiveStream(process, self.size)
            finally:
                if process.poll() is None:
                    process.terminate()

    def metadata(self, pose):
        return {
            "version": VERSION,
            "size": self.size,
            "scene_sha256": self.scene_sha256,
            "bounds": self.bounds,
            "triangles": self.triangles,
            "pose": pose.values(),
        }


class PerspectiveStream:
    def __init__(self, process, size):
        self.process = process
        self.size = size
        self.lock = threading.Lock()

    def raw_frame(self, pose):
        pose = Pose.parse(pose.values())
        with self.lock:
            self.process.stdin.write(struct.pack("<6f", *pose.values()))
            self.process.stdin.flush()
            pixels = self.process.stdout.read(self.size * self.size * 3)
        if len(pixels) != self.size * self.size * 3:
            raise RuntimeError("Incomplete Rust perspective frame")
        return pixels

    def frame(self, pose):
        image = Image.frombytes("RGB", (self.size, self.size), self.raw_frame(pose))
        with io.BytesIO() as png:
            image.save(png, format="PNG", compress_level=1)
            return png.getvalue()


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Build Everything · 自由观察</title>
<style>
body {background:#111921;color:#e8f1f8;font:1rem system-ui;margin:1rem auto;padding:0 1rem;max-width:min(95vw, 850px)}
canvas {display:block;width:min(100%, 82vh);min-height:10rem;background:#243341;outline-offset:4px}
p {margin:.6rem 0} output {font: .86rem ui-monospace,monospace;color:#b3cedf}
</style>
<h1>自由观察</h1>
<p>WASD 移动 · E/Q 升降 · 方向键转头 · Shift 加速 · 点击画面用鼠标转头 · Esc 释放鼠标</p>
<canvas id="view" tabindex="0" aria-label="Rust 透视画面"></canvas><p><output id="pose">正在加载</output></p>
<script>
const view = document.querySelector('#view'), label = document.querySelector('#pose');
const canvas = view.getContext('2d', {alpha: false});
const pressed = new Set();
const controls = new Set(['KeyW','KeyA','KeyS','KeyD','KeyE','KeyQ','ArrowUp','ArrowDown',
    'ArrowLeft','ArrowRight','ShiftLeft','ShiftRight']);
addEventListener('keydown', e => {
    if (controls.has(e.code)) { pressed.add(e.code); e.preventDefault(); }
});
addEventListener('keyup', e => pressed.delete(e.code));
addEventListener('blur', () => pressed.clear());
view.addEventListener('click', () => {
    view.focus();
    view.requestPointerLock?.()?.catch?.(() => {});
});
let pose, shown, image, busy = false, lastTime = 0;
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));
addEventListener('mousemove', e => {
    if (document.pointerLockElement === view && pose) {
        pose[3] += e.movementX * .16;
        pose[4] = clamp(pose[4] - e.movementY * .16, -90, 90);
    }
});
const key = k => Number(pressed.has(k));
const signed = (positive, negative) => key(positive) - key(negative);
async function frame(requestPose) {
    busy = true;
    try {
        const response = await fetch('/frame', {
            method:'POST',
            headers:{'Content-Type':'application/json', 'Accept':'application/octet-stream'},
            body: requestPose
        });
        if (response.status === 429) return;
        if (!response.ok) throw new Error(await response.text());
        const rgb = new Uint8Array(await response.arrayBuffer());
        if (rgb.length * 4 !== image.data.length * 3) throw new Error('画面数据长度错误');
        for (let src = 0, dst = 0; src < rgb.length; src += 3, dst += 4) {
            image.data[dst] = rgb[src];
            image.data[dst + 1] = rgb[src + 1];
            image.data[dst + 2] = rgb[src + 2];
        }
        canvas.putImageData(image, 0, 0);
        shown = requestPose;
        label.value = requestPose.slice(1,-1).split(',').map(Number).map(v => v.toFixed(2)).join('  /  ');
    } catch (err) {
        label.value = String(err);
    } finally {
        busy = false;
    }
}
function step(t) {
    const dt = Math.min(.04, (t - lastTime) / 1000);
    lastTime = t;
    pose[3] = ((pose[3] + signed('ArrowRight','ArrowLeft') * 100 * dt) % 360 + 360) % 360;
    pose[4] = clamp(pose[4] + signed('ArrowUp','ArrowDown') * 100 * dt, -90, 90);
    const yaw = pose[3] * Math.PI / 180;
    const pitch = pose[4] * Math.PI / 180;
    const distance = dt * (key('ShiftLeft') || key('ShiftRight') ? 14 : 4);
    const forward = signed('KeyW','KeyS') * distance;
    const strafe = signed('KeyD','KeyA') * distance;
    pose[0] += Math.sin(yaw) * Math.cos(pitch) * forward + Math.cos(yaw) * strafe;
    pose[1] += Math.sin(pitch) * forward + signed('KeyE','KeyQ') * distance;
    pose[2] += -Math.cos(yaw) * Math.cos(pitch) * forward + Math.sin(yaw) * strafe;
    const packet = JSON.stringify(pose);
    if (!busy && packet !== shown) frame(packet);
    requestAnimationFrame(step);
}
fetch('/meta').then(r => r.json()).then(meta => {
    pose = meta.pose;
    view.width = view.height = meta.size;
    image = canvas.createImageData(meta.size, meta.size);
    for (let i = 3; i < image.data.length; i += 4) image.data[i] = 255;
    requestAnimationFrame(step);
}).catch(err => label.value = String(err));
</script></html>
"""


def serve(observer, pose, port):
    """Accept camera poses on loopback. Every request uses the same in-memory mesh."""
    metadata = json.dumps(observer.metadata(pose)).encode()
    frame_slot = threading.Lock()
    with observer.session() as stream:

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send_data(self, payload, content_type):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)

            def valid_host(self):
                return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

            def do_GET(self):
                if not self.valid_host():
                    return self.send_error(403)
                if self.path == "/":
                    return self.send_data(HTML.encode(), "text/html; charset=utf-8")
                if self.path == "/meta":
                    return self.send_data(metadata, "application/json")
                self.send_error(404)

            def do_POST(self):
                if not self.valid_host():
                    return self.send_error(403)
                host = self.headers["Host"]
                if self.headers.get("Origin") not in (None, f"http://{host}"):
                    return self.send_error(403)
                if self.path != "/frame":
                    return self.send_error(404)
                if self.headers.get_content_type() != "application/json":
                    return self.send_error(415)
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 1 <= length <= 512:
                        raise ValueError("Pose payload must be 1..512 bytes")
                    self.connection.settimeout(5)
                    requested = Pose.parse(json.loads(self.rfile.read(length)))
                except (ValueError, OverflowError) as exc:
                    detail = str(exc).encode("ascii", "replace").decode()
                    return self.send_error(400, detail)
                except OSError as exc:
                    return self.send_error(503, str(exc))
                if not frame_slot.acquire(blocking=False):
                    return self.send_error(429, "Camera is busy. Send your latest pose.")
                try:
                    raw = self.headers.get("Accept") == "application/octet-stream"
                    if raw:
                        self.send_data(stream.raw_frame(requested), "application/octet-stream")
                    else:
                        self.send_data(stream.frame(requested), "image/png")
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except (OSError, RuntimeError) as exc:
                    self.send_error(503, str(exc))
                finally:
                    frame_slot.release()

        with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
            startup = observer.metadata(pose)
            startup["url"] = f"http://127.0.0.1:{server.server_port}/"
            print(json.dumps(startup), flush=True)
            server.serve_forever()


def write_png(path, pixels):
    with NamedTemporaryFile(dir=path.parent, suffix=".png", delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(pixels)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="Verified Build Everything scene.litematic")
    parser.add_argument("--position", type=float, nargs=3, metavar=("X", "Y", "Z"))
    parser.add_argument("--yaw", type=float, default=0, help="0 looks −Z, 90 looks +X")
    parser.add_argument("--pitch", type=float, help="Positive looks up")
    parser.add_argument("--fov", type=float, default=70, help="Perspective field of view in degrees")
    parser.add_argument("--size", type=int, help="Square image size, 32 to 1600")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--output", type=Path, help="Write one PNG")
    output.add_argument("--serve", action="store_true", help="Start the optional loopback viewer")
    parser.add_argument("--port", type=int, default=8755, help="Loopback TCP port")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    try:
        if args.output is not None and (
            args.output.suffix.lower() != ".png"
            or args.output.resolve() == args.scene.resolve()
            or (args.output.exists() and args.scene.exists() and args.output.samefile(args.scene))
        ):
            raise ValueError("Choose a separate .png output path")
        if not 0 <= args.port <= 65535:
            raise ValueError("Port must be 0..65535")
        size = args.size if args.size is not None else (384 if args.serve else 768)
        observer = Observer(args.scene, size)
        position = (
            args.position if args.position is not None else observer.initial_pose.position
        )
        pitch = args.pitch
        if pitch is None:
            pitch = 0 if args.position is not None else observer.initial_pose.pitch
        pose = Pose.parse((*position, args.yaw, pitch, args.fov))
        if args.serve:
            serve(observer, pose, args.port)
        else:
            with observer.session() as stream:
                png = stream.frame(pose)
            write_png(args.output, png)
            metadata = observer.metadata(pose)
            metadata["png"] = str(args.output.resolve())
            metadata["seconds"] = round(time.perf_counter() - start, 3)
            print(json.dumps(metadata))
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        report = getattr(exc, "report", None)
        if report is not None:
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
            return 1
        parser.exit(1, f"observer: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
