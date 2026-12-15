"""Independent, single-region block-state audit of the serialized Java blueprint."""

import hashlib
import io
import gzip
import nbtlib as nbt
import numpy as np
from .registry import DATA_VERSION, VERSION, state


def canonical(snapshot):
    ids, palette, origin = snapshot
    names = sorted({palette[i] for i in np.unique(ids)})
    lookup = {n: i for i, n in enumerate(names)}
    mapped = np.array([lookup.get(n, 0) for n in palette], dtype="<u4")[ids]
    return mapped, names, origin


def digest(snapshot):
    ids, palette, origin = canonical(snapshot)
    h = hashlib.sha256()
    h.update(str((origin, ids.shape, palette)).encode())
    h.update(ids.tobytes())
    return h.hexdigest()


def decode(blob):
    """Read positive-size v6 Main regions emitted by Build Everything."""
    root = nbt.File.parse(io.BytesIO(gzip.decompress(blob)))

    def fail(reason):
        raise ValueError(f"{VERSION} invalid .litematic: {reason}")

    if (
        any(
            type(root.get(k)) is not nbt.Int
            for k in ("Version", "MinecraftDataVersion", "SubVersion")
        )
        or root["SubVersion"] != 1
        or root["Version"] != 6
        or root["MinecraftDataVersion"] != DATA_VERSION
    ):
        fail("expected format 6 and MinecraftDataVersion 3465")
    if list(root["Regions"]) != ["Main"]:
        fail("expected one Main region")
    region = root["Regions"]["Main"]
    if any(
        region.get(k)
        for k in ("TileEntities", "Entities", "PendingBlockTicks", "PendingFluidTicks")
    ):
        fail("this release handles block states only")

    def vector(key):
        v = region[key]
        if not all(type(v[i]) is nbt.Int for i in "xyz"):
            fail(f"{key} requires three Int tags")
        return tuple(int(v[i]) for i in "xyz")

    origin = vector("Position")
    x, y, z = vector("Size")
    if min(x, y, z) < 1:
        fail("expected positive axis lengths")
    meta = root["Metadata"]
    if (
        meta["RegionCount"] != 1
        or meta["TotalVolume"] != x * y * z
        or tuple(meta["EnclosingSize"][axis] for axis in "xyz") != (x, y, z)
    ):
        fail("RegionCount, EnclosingSize or TotalVolume mismatch")
    palette = []
    for i, tag in enumerate(region["BlockStatePalette"]):
        name = tag["Name"]
        props = tag.get("Properties", {})
        if (
            type(name) is not nbt.String
            or not name.startswith("minecraft:")
            or "[" in name
            or not isinstance(props, dict)
            or any(type(v) is not nbt.String for v in props.values())
        ):
            fail(f"invalid name or property type in palette[{i}] {tag!r}")
        raw = str(name)
        if props:
            raw += "[" + ",".join(f"{k}={props[k]}" for k in sorted(props)) + "]"
        key = state(raw, f"palette[{i}]")
        if key != raw:
            fail(f"incomplete palette[{i}] {raw}, expected {key}")
        palette.append(key)
    if not palette or palette[0] != "minecraft:air":
        fail("expected air in palette slot zero")
    bits = max(2, (len(palette) - 1).bit_length())
    count = x * y * z
    data = region["BlockStates"]
    if not isinstance(data, nbt.LongArray) or len(data) != (count * bits + 63) // 64:
        fail("BlockStates length or type mismatch")
    words = np.append(np.asarray(data).astype(np.uint64), np.uint64(0))
    offset = np.arange(count, dtype=np.uint64) * bits
    idx, shift = offset >> 6, offset & 63
    cells = ((words[idx] >> shift) | (words[idx + 1] << (64 - shift))) & (
        (1 << bits) - 1
    )
    if np.count_nonzero(cells) != meta["TotalBlocks"]:
        fail("TotalBlocks mismatch")
    if cells.max() >= len(palette):
        fail("out-of-range palette index")
    return cells.reshape(y, z, x).transpose(2, 0, 1).astype(np.uint32), palette, origin


def audit(blob, expected=None):
    checked = decode(blob)
    if expected is not None and digest(expected) != digest(checked):
        raise ValueError("Roundtrip differs in position or block state")
    return checked


def verify_sponge(path, expected):
    """Sponge renumbers local coordinates. Compare its offset, palette and cells."""
    root = nbt.load(path)["Schematic"]
    if root["DataVersion"] != DATA_VERSION or root["Version"] != 3:
        raise ValueError("Expected Java 1.20.1 Sponge v3")
    offset = tuple(map(int, root["Offset"]))
    shape = tuple(int(root[k]) for k in ("Width", "Height", "Length"))
    blocks = root["Blocks"]
    palette = blocks["Palette"]
    names = [None] * len(palette)
    for raw, idx in palette.items():
        if (
            not 0 <= idx < len(names)
            or names[idx] is not None
            or state(raw, f"Sponge palette[{idx}]") != raw
        ):
            raise ValueError(f"Invalid Sponge palette entry {idx} {raw}")
        names[idx] = raw
    buf = np.asarray(blocks["Data"], dtype=np.int8).view(np.uint8)
    if np.any(buf >= 128):
        values = []
        value = shift = 0
        for byte in buf.tolist():
            value |= (byte & 127) << shift
            if byte < 128:
                values.append(value)
                value = shift = 0
            else:
                shift += 7
                if shift > 28:
                    raise ValueError("Oversized Sponge VarInt")
        if shift:
            raise ValueError("Truncated Sponge VarInt")
        buf = np.array(values, dtype=np.uint32)
    x, y, z = shape
    ids = buf.reshape(y, z, x).transpose(2, 0, 1)
    if ids.max() >= len(names) or digest((ids, names, offset)) != digest(expected):
        raise ValueError("Sponge roundtrip differs in position or block state")
