"""Find a readable, unobstructed interior camera in a checked scene."""

import argparse
import json
import math
from itertools import product
from pathlib import Path

import numpy as np

from build_everything.observer import Observer, Pose, write_png
from build_everything.verify import audit, digest


def select_view(snapshot, low, high, subjects, distance=8, fov=72):
    """Search the room's actual air cells for a view of solid subject cells."""
    ids, names, origin = snapshot

    def block(cell):
        index = tuple(a - b for a, b in zip(cell, origin))
        if any(i < 0 or i >= extent for i, extent in zip(index, ids.shape)):
            return None
        return names[ids[index]]

    def air(cell):
        return block(cell) == "minecraft:air"

    def first_hit(start, end):
        # Traverse exact voxel boundary crossings. The target ends at t=1.
        # Treat all non-air cells, including panes and chains, as opaque.
        cell = list(map(math.floor, start))
        delta = end - start
        step = [1 if d > 0 else -1 for d in delta]
        stride = [abs(1 / d) if d else math.inf for d in delta]
        boundary = [
            (i + (sign > 0) - p) / d if d else math.inf
            for i, sign, p, d in zip(cell, step, start, delta)
        ]
        while air(cell):
            distance_to_face = min(boundary)
            if distance_to_face > 1:
                return None
            for axis, crossing in enumerate(boundary):
                if math.isclose(crossing, distance_to_face):
                    cell[axis] += step[axis]
                    boundary[axis] += stride[axis]
        return tuple(cell)

    if not subjects or any(block(cell) in (None, "minecraft:air") for cell in subjects):
        raise ValueError(
            "Each subject must name an occupied voxel in the checked scene"
        )
    if any(a > b for a, b in zip(low, high)):
        raise ValueError("Room bounds must be min XYZ followed by max XYZ")
    if not math.isfinite(distance) or distance <= 0 or not 15 <= fov <= 130:
        raise ValueError("Use a positive distance and a 15–130° FOV")
    targets = np.array(subjects, dtype=float) + 0.5
    aim = targets.mean(axis=0)
    ranked = []
    cells = (range(a, b + 1) for a, b in zip(low, high))
    for cell in product(*cells):
        x, y, z = cell
        if not air(cell) or not air((x, y - 1, z)):
            continue
        start = np.array(cell, dtype=float) + (0.5, 0.62, 0.5)
        delta = aim - start
        length = np.linalg.norm(delta)
        if length < 2:
            continue
        sight = delta / length
        visible = []
        # Only count samples with a clear ray and inside the central circular
        # part of the perspective frame.
        for target, end in zip(subjects, targets):
            ray = end - start
            if np.dot(sight, ray / np.linalg.norm(ray)) < math.cos(
                math.radians(fov * 0.45)
            ):
                continue
            if first_hit(start, end) == target:
                visible.append(target)
        if not visible:
            continue
        yaw = math.degrees(math.atan2(delta[0], -delta[2]))
        pitch = math.degrees(math.atan2(delta[1], math.hypot(delta[0], delta[2])))
        pose = Pose.parse((*map(float, start), yaw, pitch, fov))
        neighbors = sum(
            air((x + dx, y, z + dz)) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
        )
        score = (
            len(visible),
            -abs(float(length) - distance) + neighbors * 0.08,
            -abs(pitch) * 0.01,
        )
        ranked.append((score, pose, cell, visible))
    if not ranked:
        raise ValueError("No interior air cell has clear line of sight to the subject")
    _, pose, cell, visible = max(ranked, key=lambda item: item[0])
    return pose, {
        "camera_cell": cell,
        "camera_state": block(cell),
        "visible_subjects": [{"position": p, "block": block(p)} for p in visible],
        "candidate_count": len(ranked),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument(
        "--room", type=int, nargs=6, required=True, help="Room min and max XYZ"
    )
    parser.add_argument("--subject", type=int, nargs=3, action="append", required=True)
    parser.add_argument(
        "--distance", type=float, default=8, help="Preferred distance in blocks"
    )
    parser.add_argument("--fov", type=float, default=72)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Output must be a separate PNG")
    observer = Observer(args.scene, 800)
    snapshot = audit(args.scene.read_bytes())
    if digest(snapshot) != observer.scene_sha256:
        raise ValueError("Scene changed while selecting the camera")
    pose, evidence = select_view(
        snapshot,
        args.room[:3],
        args.room[3:],
        [tuple(p) for p in args.subject],
        args.distance,
        args.fov,
    )
    with observer.session() as stream:
        write_png(args.output, stream.frame(pose))
    print(
        json.dumps(
            {**observer.metadata(pose), **evidence, "png": str(args.output.resolve())}
        )
    )


if __name__ == "__main__":
    main()
