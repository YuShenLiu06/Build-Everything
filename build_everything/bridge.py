"""Local GDMC HTTP 1.6.0. Only the detached worker writes blocks."""

import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from itertools import product

import numpy as np
from .verify import audit, digest
from .scene import bounds, point

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / ".jobs"


def request(port, method, path, payload=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        body = None if payload is None else json.dumps(payload).encode()
        conn.request(method, path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read().decode()
        if response.status != 200:
            raise RuntimeError(
                f"{method} {path} returned {response.status} {raw[:300]}"
            )
        return raw.strip() if path == "/version" else json.loads(raw)
    finally:
        conn.close()


def check_server(port):
    version = request(port, "GET", "/version")
    if version != "1.21.4":
        raise ValueError(f"Expected Java 1.21.4, got {version!r}")


def payload(xyz, block):
    name, _, rest = block.partition("[")
    props = dict(pair.split("=") for pair in rest[:-1].split(",")) if rest else {}
    x, y, z = xyz
    return dict(x=x, y=y, z=z, id=name, state=props)


def read_region(port, low, high):
    a, b = bounds(low, high)
    dim = [hi - lo + 1 for lo, hi in zip(a, b)]
    if int(dim[0]) * dim[1] * dim[2] > 32768:
        raise ValueError("Read at most 32768 cells per query")
    q = "&".join(
        f"{k}={v}" for k, v in zip(("x", "y", "z", "dx", "dy", "dz"), (*a, *dim))
    )
    return request(port, "GET", "/blocks?includeState=true&dimension=overworld&" + q)


def blocks_at(snapshot, offset):
    ids, palette, origin = snapshot
    off = np.array(point(offset)) + origin
    xyz = np.argwhere(ids != 0)
    if not len(xyz):
        raise ValueError("No non-air blocks to submit")
    low = point(xyz.min(axis=0) + off)
    high = point(xyz.max(axis=0) + off)
    if (
        low[1] < -64
        or high[1] > 319
        or any(abs(p[i]) >= 30000000 for p in (low, high) for i in (0, 2))
    ):
        raise ValueError(f"Java 1.21.4 outside overworld bounds {low} to {high}")
    return off, xyz


def transition(folder, job, phase, **fields):
    job.update(fields, phase=phase)
    tmp = folder / f".state-{os.getpid()}"
    tmp.write_text(json.dumps(job))
    tmp.replace(folder / "status.json")


def enqueue(path, port, offset):
    if not 1 <= port <= 65535:
        raise ValueError("Expected TCP port 1..65535")
    blob = Path(path).read_bytes()
    snapshot = audit(blob)
    _, xyz = blocks_at(snapshot, offset)
    uid = uuid.uuid4().hex
    folder = JOBS / uid
    folder.mkdir(parents=True)
    (folder / "scene.litematic").write_bytes(blob)
    job = dict(
        job=uid,
        port=port,
        offset=offset,
        blocks=len(xyz),
        acknowledged=0,
        checked=0,
        scene=digest(snapshot),
        sha256=hashlib.sha256(blob).hexdigest(),
    )
    transition(folder, job, "queued")
    try:
        with (folder / "worker.log").open("wb") as log:
            subprocess.Popen(
                [sys.executable, "-E", "-s", "-m", "build_everything.bridge", uid],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
    except Exception as exc:
        transition(folder, job, "failed", error=str(exc))
        raise
    return job


def status(uid):
    uid = uuid.UUID(uid).hex
    return json.loads((JOBS / uid / "status.json").read_text())


def worker(uid):
    folder = JOBS / uid
    job = status(uid)
    try:
        transition(folder, job, "running")
        blob = (folder / "scene.litematic").read_bytes()
        if hashlib.sha256(blob).hexdigest() != job["sha256"]:
            raise ValueError("Queued blueprint changed")
        snapshot = audit(blob)
        off, xyz = blocks_at(snapshot, job["offset"])
        ids, palette, _ = snapshot
        port = job["port"]
        check_server(port)
        expected = {}
        for pos in xyz:
            key = tuple((pos + off).tolist())
            expected[key] = payload(key, palette[ids[tuple(pos)]])
        writes = list(expected.values())
        for i in range(0, len(writes), 1024):
            batch = writes[i : i + 1024]
            reply = request(
                port,
                "PUT",
                "/blocks?dimension=overworld&doBlockUpdates=false&spawnDrops=false",
                batch,
            )
            if not isinstance(reply, list) or len(reply) != len(batch):
                raise ValueError("Incomplete GDMC acknowledgement")
            for item, r in zip(batch, reply):
                if (
                    type(r.get("status")) != int
                    or r["status"] not in (0, 1)
                    or r.get("message")
                ):
                    raise RuntimeError(f"GDMC rejected {item}: {r}")
                job["acknowledged"] += 1
            transition(folder, job, "running")
        lo = xyz.min(axis=0) + off
        hi = xyz.max(axis=0) + off
        for start in product(*(range(int(l), int(h) + 1, 24) for l, h in zip(lo, hi))):
            end = np.minimum(np.array(start) + 23, hi)
            for row in read_region(port, start, end):
                coord = point(tuple(row[k] for k in "xyz"))
                if coord not in expected:
                    continue
                target = expected.pop(coord)
                got = (row["id"], row.get("state", {}))
                if got != (target["id"], target["state"]):
                    raise ValueError(
                        f"Readback mismatch at {coord}: {got} expected {target}"
                    )
                job["checked"] += 1
        if expected:
            raise ValueError(
                f"Readback missing {len(expected)} cells including {next(iter(expected))}"
            )
        transition(folder, job, "verified")
    except Exception as exc:
        transition(folder, job, "failed", error=str(exc), partial_write_possible=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(worker(uuid.UUID(sys.argv[1]).hex))
