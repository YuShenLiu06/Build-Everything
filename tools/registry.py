"""Regenerate the compact registry from Mojang's Java 1.21.4 data report."""

import gzip
import json
import sys
from pathlib import Path

source = json.loads(Path(sys.argv[1]).read_text())
registry = {}
for name, spec in source.items():
    states = spec["states"]
    keys = sorted(spec.get("properties", {}))
    rows = [[s.get("properties", {})[k] for k in keys] for s in states]
    (default,) = (i for i, s in enumerate(states) if s.get("default"))
    registry[name] = [keys, rows, default]
payload = json.dumps(registry, sort_keys=True, separators=(",", ":")).encode()
Path("build_everything/blocks.json.gz").write_bytes(gzip.compress(payload, mtime=0))
print(len(registry), sum(len(v[1]) for v in registry.values()))
