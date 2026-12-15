"""Build Everything. Run trusted Python designs against Minecraft Java 1.20.1."""

import argparse
import inspect
import json
import sys
import traceback
from pathlib import Path

from . import (
    Scene,
    describe,
    gradient,
    grid,
    noise,
    random_field,
    state,
    surface,
    webgl,
)
from .project import build
from .render import VIEWS, prepare
from .survival import coverage, require
from .vanilla import prepare_server
from .verify import audit, digest

VIEW = {
    "description": "给用户实时看建筑、进入场景或自由飞行。Rust 生成网格，WebGL2 在本机 GPU 绘制。",
    "command": "python -m build_everything view --history out.runs --open",
    "scene": "python -m build_everything view out/scene.litematic --open",
    "native_macos": "python tools/mac.py out/scene.litematic .build/Studio.app --history out.runs && open .build/Studio.app",
    "native_backend": "macOS Apple Silicon · Metal",
    "headless_png": "python -m build_everything.observer out/scene.litematic --output still.png",
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("setup", help="compile Rust and cache verified Java resources")
    b = sub.add_parser(
        "build", help="execute a Python build() and publish local artifacts"
    )
    b.add_argument("script", type=Path)
    b.add_argument("--site", choices=["unknown", "air"], default="unknown")
    sub.add_parser("coverage")
    check = sub.add_parser("check")
    check.add_argument("file", type=Path)
    check.add_argument("--site", choices=["unknown", "air"], default="unknown")
    check.add_argument("--report", type=Path, default=Path("findings.json"))
    b.add_argument("-o", "--out", default="out")
    b.add_argument("--params", type=json.loads, default={})
    b.add_argument("--size", type=int, default=960)
    b.add_argument("--views", nargs="+", choices=VIEWS)
    b.add_argument("--camera", type=float, nargs=3, metavar=("YAW", "PITCH", "ZOOM"))
    b.add_argument(
        "--clip", type=int, nargs=6, metavar=("X1", "Y1", "Z1", "X2", "Y2", "Z2")
    )
    info = sub.add_parser("info", help="look up a tool or a block")
    info.add_argument("name", nargs="?")
    info.add_argument("--block")
    verify = sub.add_parser(
        "audit", help="re-read a v6 artifact without loading its author's code"
    )
    verify.add_argument("file", type=Path)
    verify.add_argument("--site", choices=["unknown", "air"], default="unknown")
    verify.add_argument(
        "--save", type=Path, help="create a new verified copy, never overwrite"
    )
    viewer = sub.add_parser("view", help=VIEW["description"], description=VIEW["description"])
    webgl.add_arguments(viewer)
    watch_parser = sub.add_parser("watch", help="watch static PNGs only (use view for interactive 3D)")
    watch_parser.add_argument("path", nargs="?", default="out")
    watch_parser.add_argument("--port", type=int, default=8765)
    send = sub.add_parser(
        "submit", help="queue non-air cells to an isolated local 1.20.1 bridge"
    )
    send.add_argument("file", type=Path)
    send.add_argument("--offset", nargs=3, type=int, required=True)
    send.add_argument("--port", type=int, required=True)
    sub.add_parser("status").add_argument("job")
    read = sub.add_parser("read", help="read a local 1.20.1 bridge region")
    read.add_argument("box", type=int, nargs=6)
    read.add_argument("--port", type=int, required=True)
    a = p.parse_args()
    if a.action == "view":
        raise SystemExit(webgl.launch(viewer, a))
    if a.action == "coverage":
        return coverage()
    if a.action == "setup":
        prepare_server(download=True)
        return dict(zip(("renderer", "vanilla"), map(str, prepare(download=True))))
    if a.action == "info":
        if a.block:
            return describe(a.block)
        tools = {
            fn.__name__: fn
            for fn in (
                Scene.put,
                Scene.box,
                Scene.paint,
                Scene.brush,
                Scene.commit,
                Scene.snapshot,
                Scene.get,
                grid,
                noise,
                gradient,
                surface,
                random_field,
                state,
            )
        }
        if not a.name:
            return {
                "tools": [*tools, "view"],
                "view": {"description": VIEW["description"], "command": VIEW["command"]},
                "examples": ["examples/minimal.py", "examples/island.py"],
            }
        if a.name == "view":
            return VIEW
        fn = tools[a.name]
        return {
            "signature": fn.__name__ + str(inspect.signature(fn)),
            "description": inspect.getdoc(fn),
        }
    if a.action == "build":
        views = {k: VIEWS[k] for k in a.views or []}
        if a.camera:
            views["custom"] = tuple(a.camera)
        return build(a.script, a.out, a.params, views or None, a.size, a.clip, a.site)
    if a.action in ("audit", "check"):
        data = a.file.read_bytes()
        try:
            checked = audit(data)
            report = require(checked, site=a.site)
        except Exception as err:
            from .project import write_json
            from .registry import VERSION

            path = getattr(a, "report", Path("findings.json"))
            err.report = getattr(err, "report", None) or {
                "version": VERSION,
                "verdict": "违规",
                "issues": [
                    dict(
                        rule="format",
                        position=None,
                        block=None,
                        neighbor=None,
                        why=str(err),
                        expected="Java 1.20.1 v6 Main 单区域",
                        fix="用目标版本生成完整投影并重试",
                    )
                ],
            }
            if path.resolve() == a.file.resolve():
                raise ValueError("Report must not replace the input") from err
            err.report.update(
                report_path=str(path.absolute()),
                retry=f"python -m build_everything check {a.file} --site {a.site}",
            )
            write_json(path, err.report)
            raise
        if getattr(a, "save", None):
            with a.save.open("xb") as fp:
                fp.write(data)
        return dict(
            survival=report,
            sha256_scene=digest(checked),
            shape=checked[0].shape,
            origin=checked[2],
            verified=True,
        )
    if a.action == "watch":
        from .viewer import watch

        return watch(a.path, a.port)
    from .bridge import check_server, enqueue, read_region, status

    if a.action == "submit":
        return enqueue(a.file, a.port, a.offset)
    if a.action == "status":
        return status(a.job)
    check_server(a.port)
    return read_region(a.port, a.box[:3], a.box[3:])


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        where = [
            f"{f.filename}:{f.lineno}"
            for f in frames
            if "/build_everything/" not in f.filename and not f.filename.startswith("<")
        ]
        report = getattr(exc, "report", None)
        if report and len(report.get("issues", [])) > 4:
            report = {**report, "issues": report["issues"][:4], "truncated": True}
        print(
            json.dumps(
                dict(
                    error=str(exc),
                    type=type(exc).__name__,
                    location=where[-2:],
                    report=report,
                ),
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        sys.exit(1)
