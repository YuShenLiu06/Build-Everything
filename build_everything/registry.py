"""Minecraft Java 1.20.1. Resolve omitted properties to vanilla defaults."""

from difflib import get_close_matches
from functools import lru_cache
from gzip import decompress
import json
from pathlib import Path
import re

VERSION = "Java 1.20.1"
DATA_VERSION = 3465
BLOCKS = json.loads(decompress(Path(__file__).with_name("blocks.json.gz").read_bytes()))


def describe(name):
    """Return default, allowed values and exact state count for one ID."""
    key = state(name).partition("[")[0]
    keys, rows, _ = BLOCKS[key]
    return dict(
        id=key,
        default=state(key),
        count=len(rows),
        properties={k: sorted({r[i] for r in rows}) for i, k in enumerate(keys)},
    )


def state(raw, at=None):
    """Validate and canonicalize a block string. No world or aesthetic rules."""
    try:
        if type(raw) is not str:
            raise TypeError('expected a block string, e.g. "stone"')
        return _resolve(raw)
    except (TypeError, ValueError) as exc:
        error = type(exc)(f"{VERSION} at {at}: {raw!r} — {exc}")
        error.report = {
            "version": VERSION,
            "verdict": "违规",
            "issues": [
                dict(
                    position=at,
                    block=repr(raw),
                    rule="registry",
                    neighbor=None,
                    verdict="违规",
                    expected="Java 1.20.1 方块 ID 和合法属性",
                    why=str(exc),
                    fix="按建议修正后，用 info --block 查询该 ID 的属性",
                )
            ],
        }
        raise error from None


@lru_cache(maxsize=65536)
def _resolve(raw):
    match = re.fullmatch(r"((?:[a-z0-9_.-]+:)?[a-z0-9_./-]+)(?:\[([^\[\]]+)\])?", raw)
    if not match:
        raise ValueError("use minecraft:oak_log[axis=x] or oak_log")
    name, props = match.groups()
    if ":" not in name:
        name = "minecraft:" + name
    if name not in BLOCKS:
        suggestions = get_close_matches(name, BLOCKS, n=3, cutoff=0.35)
        raise ValueError(f"unknown ID. Try {suggestions or ['minecraft:stone']}")
    keys, rows, default = BLOCKS[name]
    values = rows[default].copy()
    seen = set()
    for pair in props.split(",") if props else ():
        key, sep, value = pair.partition("=")
        if not sep or key not in keys or key in seen:
            raise ValueError(
                f"invalid or duplicate property {pair!r}. Available keys {keys}"
            )
        seen.add(key)
        idx = keys.index(key)
        options = {row[idx] for row in rows}
        if value not in options:
            raise ValueError(f"invalid {key}={value!r}. Choose {sorted(options)}")
        values[idx] = value
    if values not in rows:
        raise ValueError(
            f"invalid combination. Default {dict(zip(keys, rows[default]))}"
        )
    return name + (
        "[" + ",".join(f"{k}={v}" for k, v in zip(keys, values)) + "]" if keys else ""
    )
