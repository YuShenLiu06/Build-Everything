"""Index the official server report with Java's runtime block class and item."""

import sys, gzip, json, re
from pathlib import Path

folder = Path(sys.argv[1])
classes = {}
for line in (folder / "server_mappings").read_text().splitlines():
    if not line.startswith((" ", "#")) and " -> " in line:
        cls, token = line.split(" -> ")
        classes[token.rstrip(":")] = cls.split(".")[-1]
rows = (folder / "catalog.tsv").read_text().splitlines()
src = json.loads((folder / "generated/reports/blocks.json").read_text())
index = {}
for key, block in src.items():
    start = block["states"][0]["id"]
    _, name, c, item, tick = rows[start].split("\t")
    assert name == "Block{" + key + "}"
    assert all(s["id"] == start + i for i, s in enumerate(block["states"]))
    index[key] = [
        start,
        classes[c],
        item,
        any(rows[s["id"]].endswith("true") for s in block["states"]),
    ]
Path("build_everything/catalog.gz").write_bytes(
    gzip.compress(
        json.dumps(index, separators=(",", ":"), sort_keys=True).encode(), mtime=0
    )
)
