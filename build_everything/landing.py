"""Stable server-side admission for the exact set of world-coordinate writes."""

import json
import sys
from math import prod

import numpy as np

from .registry import VERSION, state
from .survival import require

AIR = "minecraft:air"
MARGIN = 3
MAX_VOLUME = 1_000_000
MAX_BLOCKS = 150_000
MAX_BYTES = 16 * 1024 * 1024


def position(raw):
    if type(raw) is not list or len(raw) != 3 or any(type(v) is not int for v in raw):
        raise ValueError("Expected three integer coordinates")
    return tuple(raw)


def admit(body):
    if type(body) is not dict or body.keys() != {"minecraft", "low", "high", "cells"}:
        raise ValueError(
            "Expected Minecraft version, scene bounds and exact block rows"
        )
    if body["minecraft"] != VERSION.removeprefix("Java "):
        raise ValueError(f"Expected Minecraft {VERSION}")
    low, high = position(body["low"]), position(body["high"])
    if (
        low[1] - MARGIN < -64
        or high[1] + MARGIN > 319
        or any(
            low[i] - MARGIN <= -30_000_000 or high[i] + MARGIN >= 30_000_000
            for i in (0, 2)
        )
    ):
        raise ValueError("Padded site exceeds supported Overworld bounds")
    shape = tuple(b - a + 1 for a, b in zip(low, high))
    if min(shape) < 1 or prod(n + 2 * MARGIN for n in shape) > MAX_VOLUME:
        raise ValueError("Invalid bounded site volume")
    rows = body["cells"]
    if type(rows) is not list or not 1 <= len(rows) <= MAX_BLOCKS:
        raise ValueError("Expected a bounded list of non-air block rows")

    grid = np.zeros(shape, dtype=np.uint32)
    palette = [AIR]
    lookup = {AIR: 0}
    for row in rows:
        if type(row) is not list or len(row) != 4:
            raise ValueError("Expected [x,y,z,block]")
        pos = position(row[:3])
        index = tuple(v - a for v, a in zip(pos, low))
        if any(not 0 <= i < n for i, n in zip(index, shape)) or grid[index]:
            raise ValueError(f"Repeated or out-of-bounds cell {pos}")
        raw = row[3]
        canonical = state(raw, pos)
        if raw != canonical or canonical == AIR:
            raise ValueError(
                f"Expected complete canonical non-air state at {pos}: {canonical}"
            )
        if canonical not in lookup:
            lookup[canonical] = len(palette)
            palette.append(canonical)
        grid[index] = lookup[canonical]

    report = require((grid, palette, low), site="air")
    if (
        report["vanilla_checked"] is not True
        or report["blocks"] != len(rows)
        or report["counts"]["reachable"] != len(rows)
    ):
        raise ValueError("Stable verifier did not supply complete vanilla evidence")
    return {"approved": True, "version": VERSION, "blocks": len(rows)}


def main():
    try:
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Landing request exceeds the 16 MiB limit")
        print(json.dumps(admit(json.loads(data)), ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001 - a verifier crash must become a rejection
        report = getattr(exc, "report", {})
        print(
            json.dumps(
                {
                    "approved": False,
                    "reason": str(exc)[:1000],
                    "rules": report.get("rules", {}),
                    "issues": report.get("issues", [])[:16],
                    "retry": "Fix the scene in the stable checkout, revalidate, and resubmit.",
                },
                ensure_ascii=False,
            )
        )
        return 1
    return 0
