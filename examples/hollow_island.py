"""Apply the one-block terrain shell to the approved furnished island."""

import json
from pathlib import Path

from build_everything.hollow import plan
from build_everything.project import load_verified
from build_everything.verify import digest

V2_FINGERPRINT = "75c5d923b5f035fb64f4e5d3e789a05bf801fab7764ee80b8eaa45f424f721a0"
DEFAULT_SOURCE = Path("out/scene.litematic")
REGION = (-44, 4, -36, 44, 85, 36)
PROTECT = (
    (-12, 54, -9, 26, 100, 19),  # Observatory, tower footings and terrace.
    (10, 54, -11, 26, 100, -10),  # North-east tower extension.
    (-1, 51, 15, 15, 58, 29),  # Approach and path foundation.
)


def build(source=None):
    original = load_verified(DEFAULT_SOURCE if source is None else source)
    if original.fingerprint != V2_FINGERPRINT:
        raise ValueError("This edit requires the approved furnished v2 island")
    edit, report = plan(
        original, region=REGION, thickness=1, protect=PROTECT, snow_foundation=True
    )
    report["candidate_scene_sha256"] = digest(edit.snapshot())
    print(json.dumps(report, ensure_ascii=False))
    return edit
