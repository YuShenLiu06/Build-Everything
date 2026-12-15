"""Run the pinned vanilla block methods in a short-lived JVM, without a game server."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import urllib.request
import zipfile
import numpy as np
from .registry import BLOCKS

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".build" / "vanilla"
SERVER = "84194a2f286ef7c14ed7ce0090dba59902951553"
CATALOG = json.loads(
    gzip.decompress(Path(__file__).with_name("catalog.gz").read_bytes())
)


def prepare_server(download=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    jar = Path(os.environ.get("BE_SERVER", CACHE / "server.jar")).absolute()
    if download and not jar.exists() and "BE_SERVER" not in os.environ:
        with urllib.request.urlopen(
            f"https://piston-data.mojang.com/v1/objects/{SERVER}/server.jar",
            timeout=120,
        ) as response:
            data = response.read()
        if hashlib.sha1(data).hexdigest() != SERVER:
            raise ValueError("Server bundle checksum failed")
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(jar)
    if hashlib.sha1(jar.read_bytes()).hexdigest() != SERVER:
        raise ValueError("BE_SERVER must be the official Java 1.20.1 server bundle")
    paths = []
    with zipfile.ZipFile(jar) as bundle:
        for group in ("versions", "libraries"):
            for line in bundle.read(f"META-INF/{group}.list").decode().splitlines():
                sha, _, rel = line.split("\t")
                path = CACHE / group / rel
                if (
                    not path.exists()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != sha
                ):
                    data = bundle.read(f"META-INF/{group}/{rel}")
                    if hashlib.sha256(data).hexdigest() != sha:
                        raise ValueError(f"Corrupt {rel}")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tempfile.NamedTemporaryFile(
                        dir=path.parent, delete=False
                    ) as tmp:
                        tmp.write(data)
                    Path(tmp.name).replace(path)
                paths.append(str(path))
    return os.pathsep.join(paths)


def lookup():
    names = [None] * 24135
    for key, (keys, rows, _) in BLOCKS.items():
        first = CATALOG[key][0]
        for i, row in enumerate(rows):
            props = ",".join(f"{k}={v}" for k, v in zip(keys, row))
            names[first + i] = key + (f"[{props}]" if props else "")
    return names


def checks(snapshot, site):
    ids, palette, origin = snapshot
    names = lookup()
    numbers = {name: i for i, name in enumerate(names)}
    packed = np.array([numbers[n] for n in palette], dtype=">i4")[ids]
    body = struct.pack(">6i", *origin, *ids.shape) + packed.tobytes()
    cp = prepare_server()
    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
        report = Path(folder) / "verdict"
        cmd = [
            "java",
            "-Xmx768m",
            "-cp",
            cp,
            "--source",
            "21",
            str(ROOT / "native" / "Vanilla.java"),
            site,
            str(report),
        ]
        proc = subprocess.run(
            cmd, cwd=folder, input=body, capture_output=True, timeout=90
        )
        if proc.returncode:
            raise RuntimeError(
                (proc.stderr + proc.stdout).decode(errors="replace")[-1400:]
            )
        rows = report.read_text().splitlines()
        if not rows or rows.pop() != f"checked {np.count_nonzero(packed)}":
            raise ValueError("Incomplete vanilla check")
        for row in rows:
            x, y, z, code, a, b, c, sid = row.split()
            yield (
                (int(x), int(y), int(z)),
                code,
                (int(a), int(b), int(c)),
                (names[int(sid)] if int(sid) >= 0 else None),
            )
