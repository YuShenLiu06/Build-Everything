"""Queue audited Java 1.20.1 scenes to the local Build Everything server adapter."""

import fcntl
import hashlib
import json
import os
import subprocess
import sys
import traceback
import uuid
from http.client import HTTPConnection
from itertools import product
from math import prod
from pathlib import Path
from urllib.parse import urlencode

import numpy as np

from .registry import VERSION
from .scene import bounds, point
from .verify import audit, digest

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / ".jobs"
AIR = "minecraft:air"
PADDING = 3
PROTOCOL = 2
GAME_VERSION = VERSION.removeprefix("Java ")


class BridgeError(ValueError):
    def __init__(self, reason, **report):
        super().__init__(reason)
        self.report = dict(reason=reason, **report)


def request(port, method, path, payload=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        body = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        token = os.environ.get("BE_BRIDGE_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        raw = response.read(16 * 1024 * 1024)
        if response.status != 200:
            raise BridgeError(
                f"Local bridge returned HTTP {response.status}",
                method=method,
                endpoint=path,
                response=raw[:300].decode(errors="replace"),
            )
        return json.loads(raw)
    finally:
        conn.close()


def check_server(port):
    version = request(port, "GET", "/version")
    expected = {"minecraft": GAME_VERSION, "protocol": PROTOCOL, "padding": PADDING}
    if version != expected:
        raise BridgeError(
            f"Expected the Build Everything adapter for Minecraft {VERSION}",
            actual=version,
            expected=expected,
            retry="Run the matching adapter on the isolated local test server.",
        )


def read_region(port, low, high):
    a, b = bounds(low, high)
    size = tuple(hi - lo + 1 for lo, hi in zip(a, b))
    if prod(size) > 32768:
        raise ValueError("Read at most 32768 cells per query")
    query = urlencode(dict(zip(("x", "y", "z", "dx", "dy", "dz"), (*a, *size))))
    rows = request(port, "GET", "/blocks?" + query)
    if isinstance(rows, dict):
        raise BridgeError("Server cannot read the full region", server=rows)
    if not isinstance(rows, list):
        raise BridgeError("Server returned invalid block rows")
    indexed = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 4 or not isinstance(row[3], str):
            raise BridgeError("Server returned an invalid block row", actual=row)
        p = point(row[:3])
        if p in indexed or any(v < lo or v > hi for v, lo, hi in zip(p, a, b)):
            raise BridgeError(
                "Server returned a duplicate or out-of-region cell", position=p
            )
        indexed[p] = row[3]
    if len(indexed) != prod(size):
        missing = next(
            p
            for p in product(*(range(lo, hi + 1) for lo, hi in zip(a, b)))
            if p not in indexed
        )
        raise BridgeError("Server omitted cells from the region", position=missing)
    return [payload(p, block) for p, block in indexed.items()]


def payload(xyz, block):
    name, _, rest = block.partition("[")
    props = dict(pair.split("=") for pair in rest[:-1].split(",")) if rest else {}
    x, y, z = xyz
    return {"x": x, "y": y, "z": z, "id": name, "state": props}


def state_string(row):
    suffix = ",".join(f"{k}={v}" for k, v in sorted(row["state"].items()))
    return row["id"] + ("[" + suffix + "]" if suffix else "")


def destination(snapshot, offset):
    ids, palette, origin = snapshot
    start = point(tuple(int(a) + b for a, b in zip(origin, point(offset))))
    stop = tuple(a + n - 1 for a, n in zip(start, ids.shape))
    low = tuple(v - PADDING for v in start)
    high = tuple(v + PADDING for v in stop)
    if (
        low[1] < -64
        or high[1] > 319
        or any(abs(p[i]) >= 30000000 for p in (low, high) for i in (0, 2))
    ):
        raise BridgeError(
            f"{VERSION} padded target outside Overworld bounds",
            bounds=[low, high],
            retry="Move the whole scene and its two-block margin inside the Overworld.",
        )
    expected = {}
    for pos in np.argwhere(ids != 0):
        coord = tuple(int(i) + at for i, at in zip(pos, start))
        expected[coord] = palette[ids[tuple(pos)]]
    if not expected:
        raise ValueError("No non-air blocks to submit")
    return start, stop, low, high, expected


def transition(folder, job, phase, **fields):
    job.update(fields, phase=phase)
    tmp = folder / f".state-{os.getpid()}"
    tmp.write_text(json.dumps(job))
    tmp.replace(folder / "status.json")


def admit(path, blob):
    from .project import assert_current
    from .survival import require

    assert_current(path, blob)
    snapshot = audit(blob)
    require(snapshot, site="air")
    return snapshot


def enqueue(path, port, offset):
    if type(port) != int or not 1 <= port <= 65535:
        raise ValueError("Expected TCP port 1..65535")
    source = Path(os.path.abspath(path))
    blob = source.read_bytes()
    snapshot = admit(source, blob)
    _, _, _, _, expected = destination(snapshot, offset)
    uid = uuid.uuid4().hex
    folder = JOBS / uid
    folder.mkdir(parents=True)
    (folder / "scene.litematic").write_bytes(blob)
    job = {
        "job": uid,
        "minecraft": GAME_VERSION,
        "source": str(source),
        "port": port,
        "offset": point(offset),
        "blocks": len(expected),
        "acknowledged": 0,
        "checked": 0,
        "checked_cells": 0,
        "scene": digest(snapshot),
        "sha256": hashlib.sha256(blob).hexdigest(),
    }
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
        transition(folder, job, "failed", error=str(exc), partial_write_possible=False)
        raise
    return job


def status(uid):
    uid = uuid.UUID(uid).hex
    return json.loads((JOBS / uid / "status.json").read_text())


def worker(uid):
    from .project import assert_current

    folder = JOBS / uid
    job = status(uid)
    partial = False
    stage = "validation"
    try:
        transition(folder, job, "running", stage=stage)
        blob = (folder / "scene.litematic").read_bytes()
        if hashlib.sha256(blob).hexdigest() != job["sha256"]:
            raise ValueError("Queued blueprint changed")
        source = Path(job["source"])
        snapshot = admit(source, blob)
        start, stop, low, high, expected = destination(snapshot, job["offset"])
        port = job["port"]
        stage = "preflight"
        transition(folder, job, "running", stage=stage, bounds=[low, high])
        check_server(port)
        placing = {
            "low": start,
            "high": stop,
            "cells": [(*p, s) for p, s in expected.items()],
        }
        output = source.parent
        lockpath = output.with_name(output.name + ".runs") / ".lock"
        with lockpath.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            assert_current(source, blob)
            partial = True
            reply = request(port, "POST", "/place", placing)
        if not isinstance(reply, dict) or reply.get("phase") != "placed":
            if (
                isinstance(reply, dict)
                and reply.get("phase") == "blocked"
                and reply.get("written") == 0
            ):
                partial = False
            raise BridgeError("Server did not confirm placement", server=reply)
        required_cells = prod(b - a + 1 for a, b in zip(low, high))
        if (
            reply.get("written"),
            reply.get("inspected"),
            reply.get("settled_ticks"),
        ) != (len(expected), required_cells, 40):
            raise BridgeError(
                "Server returned incomplete placement evidence", server=reply
            )
        stage = "readback"
        transition(
            folder,
            job,
            "running",
            stage=stage,
            acknowledged=reply["written"],
            inspected=reply["inspected"],
            settled_ticks=reply["settled_ticks"],
        )
        issues = []
        mismatches = 0
        for tile in product(*(range(a, b + 1, 24) for a, b in zip(low, high))):
            end = tuple(min(i + 23, b) for i, b in zip(tile, high))
            for row in read_region(port, tile, end):
                p = tuple(row[k] for k in "xyz")
                wanted = expected.get(p, AIR)
                actual = state_string(row)
                job["checked_cells"] += 1
                if actual != wanted:
                    mismatches += 1
                    if len(issues) < 32:
                        issues.append(
                            {"position": p, "expected": wanted, "actual": actual}
                        )
                elif p in expected:
                    job["checked"] += 1
        if mismatches:
            raise BridgeError(
                "Live readback differs from the submitted scene and its air margin",
                mismatches=mismatches,
                issues=issues,
                retry="Inspect the reported temporary test region before choosing a new air site.",
            )
        transition(folder, job, "verified", stage="complete")
    except Exception as exc:  # noqa: BLE001 - detached worker must record terminal failures
        traceback.print_exc()
        transition(
            folder,
            job,
            "failed",
            stage=stage,
            error=str(exc),
            diagnostic=getattr(exc, "report", None),
            partial_write_possible=partial,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(worker(uuid.UUID(sys.argv[1]).hex))
