"""Headless Rust PNG capture. For interactive GPU viewing run python -m build_everything view --help."""

import argparse
import io
import json
import math
import struct
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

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
    parser.add_argument("--size", type=int, default=768, help="Square image size, 32 to 1600")
    parser.add_argument("--output", type=Path, required=True, help="Write one PNG")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    try:
        if (
            args.output.suffix.lower() != ".png"
            or args.output.resolve() == args.scene.resolve()
            or (args.output.exists() and args.scene.exists() and args.output.samefile(args.scene))
        ):
            raise ValueError("Choose a separate .png output path")
        observer = Observer(args.scene, args.size)
        position = (
            args.position if args.position is not None else observer.initial_pose.position
        )
        pitch = args.pitch
        if pitch is None:
            pitch = 0 if args.position is not None else observer.initial_pose.pitch
        pose = Pose.parse((*position, args.yaw, pitch, args.fov))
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
