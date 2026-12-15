"""Nucleation extracts the textured mesh. The native rasterizer shades every pixel."""

from pathlib import Path
import hashlib
import json
import os
import struct
import subprocess
import tempfile
import urllib.request
from functools import lru_cache
import numpy as np
import nucleation as rust
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".build"
JAR_HASH = "0c3ec587af28e5a785c0b4a7b8a30f9a8f78f838"
DEFAULT = {
    "front": (0, 0, 1),
    "right": (90, 0, 1),
    "top": (0, 90, 1),
    "angle": (45, 30, 1),
}
VIEWS = {**DEFAULT, "left": (-90, 0, 1), "back": (180, 0, 1), "iso": (45, 35.264, 1)}


def prepare(download=False):
    """Compile Rust locally and obtain the pinned vanilla models once."""
    CACHE.mkdir(exist_ok=True)
    source = ROOT / "native" / "render.rs"
    exe = CACHE / "render"
    if not exe.exists() or source.stat().st_mtime_ns > exe.stat().st_mtime_ns:
        tmp = CACHE / f"render-{os.getpid()}"
        subprocess.run(
            ["rustc", "--edition", "2021", "-O", source, "-o", tmp], check=True
        )
        tmp.replace(exe)
    jar = Path(os.environ.get("BE_PACK", CACHE / "1.20.1.jar"))
    if not jar.exists() and "BE_PACK" not in os.environ:
        if not download:
            raise FileNotFoundError(
                "Missing local Java assets. Run python -m build_everything setup or set BE_PACK"
            )
        url = f"https://piston-data.mojang.com/v1/objects/{JAR_HASH}/client.jar"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        if hashlib.sha1(data).hexdigest() != JAR_HASH:
            raise ValueError("1.20.1 client download checksum failed")
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(jar)
    if hashlib.sha1(jar.read_bytes()).hexdigest() != JAR_HASH:
        raise ValueError("BE_PACK must point to a vanilla Java 1.20.1 client JAR")
    return exe, jar


@lru_cache(maxsize=1)
def resources(jar):
    return rust.ResourcePack.from_bytes(jar.read_bytes())


def render(scene, folder, views=None, size=960, clip=None):
    """Emit PNG files. Angles are (yaw degrees, elevation degrees, zoom)."""
    from .scene import Verified

    if type(scene) is not Verified:
        raise TypeError("Uncommitted scene. Use Scene.commit() before rendering")
    if type(size) != int or not 32 <= size <= 4096:
        raise ValueError("size must be an integer between 32 and 4096")
    views = DEFAULT if views is None else views
    if not views or any(not k.isidentifier() for k in views):
        raise ValueError("use named camera views")
    for view in views.values():
        if (
            len(view) != 3
            or not all(type(i) in (int, float) and np.isfinite(i) for i in view)
            or not 1e-6 <= view[2] <= 1e6
            or any(abs(v) > 1e8 for v in view[:2])
        ):
            raise ValueError(
                "camera expects finite yaw and elevation within ±1e8, zoom 1e-6..1e6"
            )
    exe, jar = prepare()
    body, nt = mesh_payload(scene, jar, size, list(views.values()), clip)
    return _frames(exe, body, folder, views, size, nt)


def mesh_payload(scene, jar, size, cameras=(), clip=None):
    """Serialize the validated model mesh for the native batch or observer."""
    from .scene import render_input

    scene = render_input(scene, clip)
    _, palette, _ = scene.snapshot()
    pack = resources(jar)
    available = set(json.loads(pack.list_blockstates_json()))
    missing = {s.split("[")[0] for s in palette} - available - {"minecraft:air"}
    if missing:
        raise ValueError(f"Missing 1.20.1 resource models {sorted(missing)}")
    cfg = rust.MeshConfig.create()
    cfg.set_ambient_occlusion(True)
    cfg.set_ao_intensity(0.85)
    cfg.set_greedy_meshing(False)
    if not scene._native.block_count():
        header = struct.pack("<6I", 0, 0, 0, 0, size, len(cameras))
        return header + np.asarray(cameras, dtype="<f4").tobytes(), 0
    mesh = rust.RawMeshExport.create(scene._native, pack, cfg)
    nv, nt = mesh.vertex_count(), mesh.triangle_count()

    def attr(name, stride):
        buf = np.empty(nv * stride, dtype="<f4")
        getattr(mesh, "copy_" + name)(buf)
        return buf.reshape(nv, stride)

    vertices = np.column_stack(
        [
            attr("positions", 3),
            attr("normals", 3),
            attr("uvs", 2),
            attr("colors", 4)[:, :3],
        ]
    )
    indices = np.empty(nt * 3, dtype="<u4")
    mesh.copy_indices(indices)
    texture = np.empty(mesh.texture_rgba_len(), dtype="u1")
    mesh.copy_texture_rgba(texture)
    header = struct.pack(
        "<6I", nv, nt, mesh.texture_width(), mesh.texture_height(), size, len(cameras)
    )
    body = b"".join(
        [
            header,
            np.asarray(cameras, dtype="<f4").tobytes(),
            vertices.tobytes(),
            indices.tobytes(),
            texture.tobytes(),
        ]
    )
    return body, nt


def _frames(exe, body, folder, views, size, nt):
    result = subprocess.run(
        [exe], input=body, stdout=subprocess.PIPE, check=True
    ).stdout
    stride = size * size * 3
    if len(result) != stride * len(views):
        raise RuntimeError("Incomplete native render")
    Path(folder).mkdir(exist_ok=True, parents=True)
    for i, name in enumerate(views):
        pixels = result[i * stride : (i + 1) * stride]
        Image.frombytes("RGB", (size, size), pixels).save(
            Path(folder) / f"{name}.png", compress_level=2
        )
    return nt
