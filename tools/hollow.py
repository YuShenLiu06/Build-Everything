"""Optionally hollow a verified projection into a separate build output."""

import argparse
import json
import sys
from pathlib import Path

from build_everything.hollow import hollow, plan
from build_everything.project import build as publish
from build_everything.project import load_verified


def build(source, region=None, thickness=1, protect=(), snow_foundation=False):
    source = load_verified(source)
    edit, report = plan(source, region, thickness, protect, snow_foundation)
    print(json.dumps(report, ensure_ascii=False))
    return edit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("-o", "--out", type=Path)
    mode.add_argument("--estimate", action="store_true")
    parser.add_argument("--region", type=int, nargs=6)
    parser.add_argument("--protect", type=int, nargs=6, action="append", default=[])
    parser.add_argument("--thickness", type=int, default=1)
    parser.add_argument("--snow-foundation", action="store_true")
    parser.add_argument("--size", type=int, default=960)
    args = parser.parse_args()
    if args.out is not None and args.out.resolve() == args.source.resolve().parent:
        parser.error("Choose separate output from the source build")
    options = {
        "region": args.region,
        "thickness": args.thickness,
        "protect": args.protect,
        "snow_foundation": args.snow_foundation,
    }
    try:
        if args.estimate:
            _, result = hollow(load_verified(args.source), **options)
        else:
            result = publish(
                __file__,
                args.out,
                size=args.size,
                site="air",
                params={"source": str(args.source), **options},
            )
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        print(
            json.dumps(getattr(exc, "report", {"error": str(exc)}), ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
