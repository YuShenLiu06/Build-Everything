"""Build a local-only Metal reader, pinning an admitted scene to its GPU data."""

import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from build_everything.project import load_verified
from build_everything.render import mesh_payload, prepare


from build_everything.history import regions


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", type=Path)
    p.add_argument("scene", type=Path)
    p.add_argument("app", type=Path)
    p.add_argument("--cache", type=Path, default=ROOT / ".build" / "local-metal")
    p.add_argument(
        "--inside", type=float, nargs=6, default=[7.5, 59.4, 10.5, 0, 13, 78]
    )
    a = p.parse_args()
    path = a.scene.absolute()
    scene = load_verified(path)
    _, jar = prepare()
    raw, nt = mesh_payload(scene, jar, 0)
    if not nt:
        raise ValueError("No nonempty geometry")
    raw, groups = regions(raw)
    digest = hashlib.sha256(raw).hexdigest()
    cache = a.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    mesh = cache / (digest + ".mesh")
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as f:
        f.write(raw)
    Path(f.name).replace(mesh)
    if a.app.suffix != ".app" or a.app.exists():
        raise ValueError("Choose a new .app path")
    res = a.app / "Contents" / "Resources"
    binary = a.app / "Contents" / "MacOS" / "Island"
    res.mkdir(parents=True)
    binary.parent.mkdir()
    payload = dict(
        history=str(a.history.resolve()) if a.history else None,
        groups=groups,
        mesh=str(mesh),
        digest=digest,
        scene=str(path.resolve()),
        artifact=scene.artifact_hash,
        fingerprint=scene.fingerprint,
        blocks=scene.report["blocks"],
        inside=a.inside,
    )
    (res / "local.json").write_text(json.dumps(payload))
    (res / "island.metal").write_bytes((ROOT / "native/mac/island.metal").read_bytes())
    (res.parent / "Info.plist").write_bytes(
        plistlib.dumps(
            dict(
                CFBundleIdentifier="local.buildeverything.island."
                + digest[:12]
                + ("live" if a.history else ""),
                CFBundleName="Build Everything",
                CFBundleExecutable="Island",
                CFBundlePackageType="APPL",
                CFBundleVersion="1",
                CFBundleShortVersionString="0.1",
                NSHighResolutionCapable=True,
                LSMinimumSystemVersion="14.0",
                NSPrincipalClass="NSApplication",
            )
        )
    )
    subprocess.run(
        [
            "swiftc",
            "-O",
            "-target",
            "arm64-apple-macosx14.0",
            "-module-cache-path",
            str(cache / "modules"),
            str(ROOT / "native/mac/Island.swift"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run(
        ["xattr", "-d", "com.apple.FinderInfo", str(a.app)], stderr=subprocess.DEVNULL
    )
    subprocess.run(["codesign", "-s", "-", "--force", str(a.app)], check=True)
    print(
        json.dumps(
            dict(
                groups=len(groups),
                fingerprint=scene.fingerprint,
                triangles=nt,
                app=str(a.app),
            )
        )
    )


if __name__ == "__main__":
    main()
