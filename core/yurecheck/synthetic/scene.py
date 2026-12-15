import hashlib
import math

from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Affine
from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import chain, header
from yurecheck.synthetic.header import Engine
from yurecheck.trace import summary
from yurecheck.trace.store import Recording

SWAY_M = 0.05
SWAY_HZ = 1.0
IDENTITY = (0.0, 0.0, 0.0, 1.0)
TICK: dict[str, Json] = {
    "inner_missing_reason": None,
    "skipped": False,
    "interpolated": False,
    "discarded": False,
    "transform_committed": True,
    "render_submitted": False,
    "readback_source_tick": None,
    "readback_complete": True,
    "lod": 0,
    "reset": False,
    "teleport": False,
}


def pose(time: float) -> list[Affine]:
    sway = SWAY_M * math.sin(2.0 * math.pi * SWAY_HZ * time)
    root = chain.SKELETON.bones[0].rest_local
    moved = ((*root[0][:3], root[0][3] + sway), root[1], root[2])
    return [moved, *(bone.rest_local for bone in chain.SKELETON.bones[1:])]


def world(locals_: list[Affine]) -> list[list[float]]:
    return [list(point) for point in skeleton.positions(skeleton.world(chain.PARENTS, locals_))]


def tick_row(frame: int, fps: int, primary: list[Affine]) -> dict[str, Json]:
    return {
        **TICK,
        "tick": frame,
        "primary_sample": frame,
        "primary_sha256": hashlib.sha256(arrays.of(nested(primary), "<f8").tobytes()).hexdigest(),
        "outer_dt": 1.0 / fps,
        "inner_dts": [1.0 / fps],
        "solver_update": frame,
    }


def nested(locals_: list[Affine]) -> list[list[list[float]]]:
    return [[list(row) for row in affine] for affine in locals_]


def recording(engine: Engine, frames: int, fps: int) -> Recording:
    poses = [pose(frame / fps) for frame in range(frames)]
    locals_ = [nested(found) for found in poses]
    positions = [world(found) for found in poses]
    ticks = [tick_row(frame, fps, poses[frame]) for frame in range(frames)]
    loaded = {
        "dt": arrays.of([1.0 / fps] * frames, "<f8"),
        "frame_tags": arrays.of([0.0] * frames, "|u1"),
        "bones/primary": arrays.of(locals_, "<f8"),
        "bones/final": arrays.of(locals_, "<f8"),
        "bones/pos": arrays.of(positions, "<f4"),
        "bones/rot": arrays.of([[list(IDENTITY)] * len(chain.PARENTS)] * frames, "<f4"),
    }
    return Recording(
        header=header.header(engine, frames, fps),
        arrays=loaded,
        ticks=ticks,
        events=[],
        summary=summary.count(loaded, ticks),
    )
