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
TELEPORT_M = 0.5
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


def pose(time: float, shift: float = 0.0) -> list[Affine]:
    sway = SWAY_M * math.sin(2.0 * math.pi * SWAY_HZ * time)
    root = chain.SKELETON.bones[0].rest_local
    moved = ((*root[0][:3], root[0][3] + sway + shift), root[1], root[2])
    return [moved, *(bone.rest_local for bone in chain.SKELETON.bones[1:])]


def world(locals_: list[Affine]) -> list[list[float]]:
    return [list(point) for point in skeleton.positions(skeleton.world(chain.PARENTS, locals_))]


def tick_row(frame: int, fps: int, primary: list[Affine], teleport: bool = False) -> dict[str, Json]:
    return {
        **TICK,
        "tick": frame,
        "primary_sample": frame,
        "primary_sha256": hashlib.sha256(arrays.of(nested(primary), "<f8").tobytes()).hexdigest(),
        "outer_dt": 1.0 / fps,
        "inner_dts": [1.0 / fps],
        "solver_update": frame,
        "teleport": teleport,
    }


def described(
    engine: Engine, frames: int, fps: int, tool_enabled: bool, delay: int, teleport_tick: int | None, repeat: int
) -> dict[str, Json]:
    base = header.header(engine, frames, fps)
    label = f"synthetic-run/{engine}/{frames}/{fps}/{tool_enabled}/{delay}/{teleport_tick}"
    return {
        **base,
        "run": {**header.RUN, "run_id": header.digest(label), "attempt_id": f"{repeat + 1:04d}"},
        "tool": {**header.TOOL, "enabled": tool_enabled, "output_delay_ticks": delay},
        "repeat": {**header.REPEAT, "index": repeat},
    }


def nested(locals_: list[Affine]) -> list[list[list[float]]]:
    return [[list(row) for row in affine] for affine in locals_]


def recording(
    engine: Engine,
    frames: int,
    fps: int,
    *,
    tool_enabled: bool = True,
    delay: int = 0,
    teleport_tick: int | None = None,
    repeat: int = 0,
) -> Recording:
    jumped = frames if teleport_tick is None else teleport_tick
    poses = [pose(frame / fps, TELEPORT_M if frame >= jumped else 0.0) for frame in range(frames)]
    shown = [poses[max(frame - delay, 0)] for frame in range(frames)]
    ticks = [tick_row(frame, fps, poses[frame], frame == teleport_tick) for frame in range(frames)]
    loaded = {
        "dt": arrays.of([1.0 / fps] * frames, "<f8"),
        "frame_tags": arrays.of([0.0] * frames, "|u1"),
        "bones/primary": arrays.of([nested(found) for found in poses], "<f8"),
        "bones/final": arrays.of([nested(found) for found in shown], "<f8"),
        "bones/pos": arrays.of([world(found) for found in shown], "<f4"),
        "bones/rot": arrays.of([[list(IDENTITY)] * len(chain.PARENTS)] * frames, "<f4"),
    }
    return Recording(
        header=described(engine, frames, fps, tool_enabled, delay, teleport_tick, repeat),
        arrays=loaded,
        ticks=ticks,
        events=[],
        summary=summary.count(loaded, ticks),
    )
