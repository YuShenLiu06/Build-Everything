#!/bin/sh
# Rebuild a new private timeline. Keep existing generations and caches intact.
set -eu
cd "$(dirname "$0")/.."
base=.build/demo
if test -e "$base.runs" || test -e .build/Island.app; then
  echo 'Existing demo retained. Choose another clone for a new timeline.' >&2
  exit 2
fi
python -m build_everything build examples/island.py --site air -o "$base" --params '{"interior":false}'
python -m build_everything build examples/island.py --site air -o "$base"
python -m build_everything build examples/hollow_island.py --site air -o "$base" --params '{"source":".build/demo/scene.litematic"}'
if [ "$(uname -sm)" = "Darwin arm64" ]; then
  python tools/mac.py "$base/scene.litematic" .build/Island.app --history "$base.runs"
fi
echo 'To observe these versions, run python -m build_everything.webgl --history .build/demo.runs --port 8757 --observatory-views'
