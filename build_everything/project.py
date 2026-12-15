"""A successful build publishes a new local generation. Failed builds leave the last result in place."""

from pathlib import Path
from time import perf_counter
import os
import runpy
import json
import contextlib
import sys
import tempfile
import shutil
import uuid
import numpy as np
from .scene import Scene
from .registry import VERSION
from .render import render, DEFAULT
from .verify import audit, digest, verify_sponge


def script_scene(path, params):
    path = Path(path).resolve()
    sys.path.insert(0, str(path.parent))
    try:
        with contextlib.redirect_stdout(sys.stderr):
            design = runpy.run_path(str(path))
            result = design["build"](**params)
    finally:
        sys.path.pop(0)
    if not isinstance(result, Scene):
        raise TypeError(f"{VERSION}: build() must return a Scene")
    return result


def build(script, out="out", params=None, views=None, size=960, clip=None):
    start = perf_counter()
    if params is not None and type(params) is not dict:
        raise TypeError("--params expects a JSON object")
    scene = script_scene(script, params or {})
    snapshot = scene.snapshot()
    modeled = perf_counter()
    out = Path(out)
    out = out.parent.resolve() / out.name
    if out.exists() and not out.is_symlink():
        raise ValueError(f"{out} already exists. Choose a new output name.")
    store = out.with_name(out.name + ".runs")
    store.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=store))
    link = out.with_name("." + out.name + "-" + uuid.uuid4().hex)
    try:
        projection = folder / "scene.litematic"
        scene.native.save_to_file(str(projection))
        ids, names, origin = audit(projection.read_bytes(), snapshot)
        scene.native.save_to_file(str(folder / "scene.schem"))
        verify_sponge(folder / "scene.schem", snapshot)
        counts = np.bincount(ids.ravel(), minlength=len(names))
        materials = {
            k: int(n) for k, n in zip(names, counts) if n and k != "minecraft:air"
        }
        checked = perf_counter()
        framed = scene.clip(clip[:3], clip[3:]) if clip is not None else scene
        triangles = render(framed, folder, views, size)
        finished = perf_counter()
        views = DEFAULT if views is None else views
        info = dict(
            version=VERSION,
            run=folder.name,
            blocks=sum(materials.values()),
            origin=origin,
            shape=ids.shape,
            states=len(materials),
            sha256_scene=digest(snapshot),
            verified=True,
            preview_triangles=triangles,
            views=views,
            clip=clip,
            pixels=size,
            seconds={
                k: round(b - a, 4)
                for k, a, b in [
                    ("model", start, modeled),
                    ("export_verify", modeled, checked),
                    ("render_png", checked, finished),
                    ("total", start, finished),
                ]
            },
        )
        (folder / "materials.json").write_text(json.dumps(materials, indent=2))
        (folder / "result.json").write_text(json.dumps(info, indent=2))
        link.symlink_to(folder.relative_to(out.parent), target_is_directory=True)
        link.replace(out)
    except BaseException:
        link.unlink(missing_ok=True)
        shutil.rmtree(folder)
        raise
    return info
