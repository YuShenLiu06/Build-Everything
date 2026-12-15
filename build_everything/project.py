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
from .scene import Scene, Verified
import hashlib
import fcntl
from .registry import VERSION
from .render import render, DEFAULT
from .verify import audit, digest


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


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def load_verified(path):
    """Independently replay survival checks on the actual file in an empty site."""
    path = Path(path).resolve()
    receipt = path.with_name("result.json")
    if not receipt.is_file():
        raise ValueError("Missing build receipt result.json")
    blob = path.read_bytes()
    meta = json.loads(receipt.read_bytes())
    snapshot = audit(blob)
    if (
        meta.get("version") != VERSION
        or meta.get("artifact_sha256") != sha(blob)
        or meta.get("sha256_scene") != digest(snapshot)
    ):
        raise ValueError("Scene fingerprint does not match build receipt")
    return Verified._verify(snapshot, "air", lambda: blob)


def assert_current(path, blob):
    """Reject stale builds, including preserved files after an unsuccessful edit."""
    path = Path(os.path.abspath(path))
    out = path.parent
    if not out.is_symlink() or path.name != "scene.litematic":
        raise ValueError("Submit the current output link, e.g. out/scene.litematic")
    store = out.with_name(out.name + ".runs")
    last = json.loads((store / "attempt.json").read_bytes())
    if (
        last.get("status") != "passed"
        or last.get("run") != out.resolve().name
        or out.resolve().parent != store.resolve()
        or last.get("sha256") != sha(blob)
        or path.read_bytes() != blob
    ):
        raise ValueError(
            "Stale or changed build. Commit a new checked build before submission"
        )


def write_json(path, report):
    tmp = path.with_name("." + path.name + uuid.uuid4().hex)
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    tmp.replace(path)


def build(
    script, out="out", params=None, views=None, size=960, clip=None, site="unknown"
):
    out = Path(out)
    out = out.parent.resolve() / out.name
    store = out.with_name(out.name + ".runs")
    if out.exists() and not out.is_symlink():
        raise ValueError(f"{out} already exists. Choose a new output name.")
    if out.is_symlink() and out.resolve().parent != store.resolve():
        raise ValueError("Refusing to replace an unrelated link")
    store.mkdir(exist_ok=True, parents=True)
    marker = store / "attempt.json"
    with (store / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        write_json(marker, {"status": "checking"})
        try:
            report = _build(script, out, params, views, size, clip, site)
            write_json(
                marker,
                {
                    "status": "passed",
                    "run": report["run"],
                    "sha256": report["artifact_sha256"],
                },
            )
            return report
        except BaseException as exc:
            failure = getattr(exc, "report", None) or {
                "error": str(exc),
                "version": VERSION,
                "issues": [
                    dict(
                        rule="input",
                        position=None,
                        neighbor=None,
                        block=None,
                        expected="有效建造脚本、参数和输出路径",
                        why=str(exc),
                        fix="按错误消息修改调用参数或设计代码并重新构建",
                    )
                ],
            }
            problem = store / ("failure-" + uuid.uuid4().hex + ".json")
            failure.update(
                retained=str(out.resolve()) if out.exists() else None,
                report_path=str(problem),
                retry={
                    "script": str(script),
                    "params": params,
                    "site": site,
                    "out": str(out),
                },
            )
            write_json(problem, failure)
            exc.report = failure
            write_json(marker, {"status": "failed", "report": str(problem)})
            raise


def _build(script, out, params, views, size, clip, site):
    start = perf_counter()
    if params is not None and type(params) is not dict:
        raise TypeError("--params expects a JSON object")
    draft = script_scene(script, params or {})
    modeled = perf_counter()
    scene = draft.commit(site)
    snapshot = scene.snapshot()
    admitted = perf_counter()
    store = out.with_name(out.name + ".runs")
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=store))
    link = out.with_name("." + out.name + "-" + uuid.uuid4().hex)
    try:
        projection = folder / "scene.litematic"
        scene.export(projection)
        ids, names, origin = audit(projection.read_bytes(), snapshot)
        scene.export(folder / "scene.schem")
        counts = np.bincount(ids.ravel(), minlength=len(names))
        materials = {
            k: int(n) for k, n in zip(names, counts) if n and k != "minecraft:air"
        }
        checked = perf_counter()
        triangles = render(scene, folder, views, size, clip)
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
            artifact_sha256=sha(projection.read_bytes()),
            survival=scene.report,
            png={p.name: sha(p.read_bytes()) for p in folder.glob("*.png")},
            verified=True,
            preview_triangles=triangles,
            views=views,
            clip=clip,
            pixels=size,
            seconds={
                k: round(b - a, 4)
                for k, a, b in [
                    ("model", start, modeled),
                    ("survival", modeled, admitted),
                    ("export_verify", admitted, checked),
                    ("render_png", checked, finished),
                    ("total", start, finished),
                ]
            },
        )
        from .history import stage

        history = stage(scene, folder, info)
        info["seconds"]["history"] = round(perf_counter() - finished, 4)
        info["seconds"]["total"] = round(perf_counter() - start, 4)
        (folder / "materials.json").write_text(json.dumps(materials, indent=2))
        (folder / "result.json").write_text(json.dumps(info, indent=2))
        link.symlink_to(folder.relative_to(out.parent), target_is_directory=True)
        old = os.readlink(out) if out.is_symlink() else None
        link.replace(out)
        try:
            write_json(store / "history.json", history)
        except BaseException:
            if old is None:
                out.unlink()
            else:
                link.symlink_to(old)
                link.replace(out)
            raise
    except BaseException:
        link.unlink(missing_ok=True)
        shutil.rmtree(folder)
        raise
    return info
