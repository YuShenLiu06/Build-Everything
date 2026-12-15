"""Check a fixed design in fresh CLI processes. Never writes to the live output."""

import hashlib
import json
import platform
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from PIL import Image

BASELINE = "75c5d923b5f035fb64f4e5d3e789a05bf801fab7764ee80b8eaa45f424f721a0"


def run(dest, *args):
    start = time.perf_counter()
    cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "build_everything",
            "build",
            "examples/island.py",
            "--site",
            "air",
            "-o",
            str(dest),
            *args,
        ],
        check=True,
        capture_output=True,
    )
    elapsed = time.perf_counter() - start
    info = json.loads(cli.stdout)
    assert info["verified"] and info["preview_triangles"] > 0
    images = {}
    for name in info["views"]:
        with Image.open(dest / (name + ".png")) as im:
            assert (
                im.size == (960, 960)
                and len(set(im.crop((0, 480, 960, 481)).get_flattened_data())) > 10
            )
            images[name] = hashlib.sha256(im.tobytes()).hexdigest()
    return dict(wall=round(elapsed, 4), **info["seconds"]), info, images


def main():
    samples = {"four": [], "single": []}
    expected = {}
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "test"
        for _ in range(5):
            for key, args in (("four", []), ("single", ["--views", "angle"])):
                elapsed, info, images = run(dest, *args)
                assert info["sha256_scene"] == BASELINE
                assert list(images) == (
                    ["front", "right", "top", "angle"] if key == "four" else ["angle"]
                )
                for view, pixels in images.items():
                    assert expected.setdefault(view, pixels) == pixels
                samples[key].append(elapsed)
        _, variant, changed = run(
            dest, "--params", '{"seed":73,"trees":9}', "--views", "angle"
        )
        assert (
            variant["sha256_scene"] != BASELINE
            and changed["angle"] != expected["angle"]
        )
        _, section, _ = run(
            dest,
            "--camera",
            "-28",
            "16",
            "1.02",
            "--clip",
            "-8",
            "53",
            "0",
            "25",
            "80",
            "14",
        )
        assert (
            section["sha256_scene"] == BASELINE
            and section["preview_triangles"] < info["preview_triangles"]
        )
    summary = {}
    for key, runs in samples.items():
        summary[key] = {}
        for field in runs[0]:
            times = [r[field] for r in runs]
            summary[key][field] = {
                "median": statistics.median(times),
                "min": min(times),
                "max": max(times),
            }
    print(
        json.dumps(
            dict(
                platform=platform.platform(),
                python=platform.python_version(),
                seconds=summary,
                samples=samples,
                scene=BASELINE,
                variant=variant["sha256_scene"],
                pixels=expected,
                section_triangles=section["preview_triangles"],
                failures=0,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
