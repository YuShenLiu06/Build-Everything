"""Publish an immutable local mesh and exact spatial diff per successful build."""

import hashlib
import json
import struct
import time
import numpy as np
from .verify import audit, digest
from .render import mesh_payload, prepare


def regions(raw):
    """Group whole triangles. Each conservative bounding box encloses every vertex."""
    nv, nt = struct.unpack_from("<2I", raw)
    if not nt:
        return raw, []
    first = 24 + nv * 44
    points = np.frombuffer(raw, dtype="<f4", count=nv * 11, offset=24).reshape(-1, 11)[
        :, :3
    ]
    indices = np.frombuffer(raw, dtype="<u4", count=nt * 3, offset=first).reshape(-1, 3)
    pos = points[indices]
    cell = np.floor(pos.mean(axis=1) / 16).astype(np.int32)
    order = np.lexsort(cell.T)
    cuts = np.flatnonzero(np.any(np.diff(cell[order], axis=0), axis=1)) + 1
    groups = []
    for selection in np.split(order, cuts):
        local = pos[selection]
        groups.append(
            dict(
                n=len(selection) * 3,
                low=local.min(axis=(0, 1)).tolist(),
                high=local.max(axis=(0, 1)).tolist(),
            )
        )
    return raw[:first] + indices[order].tobytes() + raw[first + nt * 12 :], groups


def delta(previous, current):
    def cells(snapshot):
        grid, names, origin = snapshot
        points = np.argwhere(grid != 0)
        return dict(
            zip(
                map(tuple, (points + origin).tolist()),
                np.asarray(names, dtype=object)[grid[tuple(points.T)]].tolist(),
            )
        )

    a, b = cells(previous), cells(current)
    rows = []
    counts = {"added": 0, "removed": 0, "changed": 0}
    for p in sorted(a.keys() | b.keys()):
        old, new = a.get(p), b.get(p)
        if old == new:
            continue
        counts["added" if old is None else "removed" if new is None else "changed"] += 1
        rows.append([*p, old or "minecraft:air", new or "minecraft:air"])
    center = np.mean([r[:3] for r in rows], axis=0) if rows else None
    focus = (
        min(rows, key=lambda r: sum((r[i] - center[i]) ** 2 for i in range(3)))[:3]
        if rows
        else None
    )
    return rows, dict(**counts, focus=focus)


def stage(scene, folder, info):
    store = folder.parent
    history = store / "history.json"
    versions = json.loads(history.read_bytes())["versions"] if history.exists() else []
    rows = []
    summary = dict(added=0, removed=0, changed=0, focus=None)
    if versions:
        prev = versions[-1]
        blob = (store / prev["run"] / "scene.litematic").read_bytes()
        if hashlib.sha256(blob).hexdigest() != prev["artifact_sha256"]:
            raise ValueError("Previous generation changed on disk")
        original = audit(blob)
        if digest(original) != prev["sha256_scene"]:
            raise ValueError("Previous generation changed")
        if scene.fingerprint != prev["sha256_scene"]:
            rows, summary = delta(original, scene.snapshot())
    (folder / "diff.json").write_text(json.dumps(rows, separators=(",", ":")))
    raw, nt = mesh_payload(scene, prepare()[1], 0)
    raw, sections = regions(raw)
    (folder / "mesh.bin").write_bytes(raw)
    (folder / "sections.json").write_text(json.dumps(sections, separators=(",", ":")))
    version = dict(
        run=folder.name,
        blocks=info["blocks"],
        sha256_scene=scene.fingerprint,
        artifact_sha256=scene.artifact_hash,
        mesh_sha256=hashlib.sha256(raw).hexdigest(),
        sections_sha256=hashlib.sha256(
            (folder / "sections.json").read_bytes()
        ).hexdigest(),
        triangles=nt,
        number=len(versions) + 1,
        published=time.time(),
        **summary,
    )
    info.update(generation=version["number"], diff=summary)
    return dict(versions=[*versions, version])
