import math

from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import header
from yurecheck.synthetic.header import Engine
from yurecheck.trace.store import Recording

REST = ((0.0, 1.0, 0.0), (0.0, -0.1, 0.0), (0.0, -0.1, 0.0), (0.0, -0.1, 0.0))
SWAY_M = 0.05
SWAY_HZ = 1.0
IDENTITY = (0.0, 0.0, 0.0, 1.0)


def local(offset: tuple[float, float, float]) -> list[list[float]]:
    return [[1.0, 0.0, 0.0, offset[0]], [0.0, 1.0, 0.0, offset[1]], [0.0, 0.0, 1.0, offset[2]]]


def pose(time: float) -> list[tuple[float, float, float]]:
    root = (REST[0][0] + SWAY_M * math.sin(2.0 * math.pi * SWAY_HZ * time), REST[0][1], REST[0][2])
    return [root, *REST[1:]]


def world(offsets: list[tuple[float, float, float]]) -> list[list[float]]:
    found: list[list[float]] = []
    x = y = z = 0.0
    for offset in offsets:
        x, y, z = x + offset[0], y + offset[1], z + offset[2]
        found.append([x, y, z])
    return found


def recording(engine: Engine, frames: int, fps: int) -> Recording:
    poses = [pose(frame / fps) for frame in range(frames)]
    locals_ = [[local(offset) for offset in offsets] for offsets in poses]
    positions = [world(offsets) for offsets in poses]
    ticks: list[dict[str, Json]] = [{"tick": frame} for frame in range(frames)]
    return Recording(
        header=header.header(engine, frames, fps),
        arrays={
            "dt": arrays.of([1.0 / fps] * frames, "<f8"),
            "frame_tags": arrays.of([0.0] * frames, "|u1"),
            "bones/primary": arrays.of(locals_, "<f8"),
            "bones/final": arrays.of(locals_, "<f8"),
            "bones/pos": arrays.of(positions, "<f4"),
            "bones/rot": arrays.of([[list(IDENTITY)] * len(REST)] * frames, "<f4"),
        },
        ticks=ticks,
        events=[],
        summary={"frames": frames},
    )
