import hashlib
from collections.abc import Mapping
from dataclasses import replace

from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Affine, Bone, Skeleton
from yurecheck.engine import job
from yurecheck.engine.job import Job, JobBone, Tick, Tool
from yurecheck.ext import arrays, tokens
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.metrics.penetration import Surface
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.rot import IDENTITY, Quat
from yurecheck.synthetic import header, scene
from yurecheck.synthetic.chain import at
from yurecheck.trace import store, summary
from yurecheck.trace.store import Recording

FRAMES = 4
FPS = 60
THIRD_TURN: Quat = (0.5, 0.5, 0.5, 0.5)
THIRD_TURN_ROWS = ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
BONES = (
    Bone("根", -1, at(0.25, 1.0, 0.5), "hips"),
    Bone("left", 0, at(0.5, 0.25, 0.125), None),
    Bone("up", 0, at(0.125, 0.5, 0.25), None),
    Bone("front", 0, at(0.375, 0.125, 0.5), None),
)
SKELETON = Skeleton("synthetic-job", BONES, (0, 1, 2, 3))
PATCH = Surface(
    ((0.125, 0.25, 0.125), (0.375, 0.25, 0.125), (0.375, 0.5, 0.25), (0.125, 0.5, 0.25)), ((0, 1, 2), (0, 2, 3))
)
LIFT_M = 2.0**-14
CLOTH = "yrcf"
CAPE = "cape@0.1-b_2"
CAPE_POINTS = ((-0.75, 0.125, 0.0625), (0.0625, -0.25, -0.125))
RECEIVED: Mapping[str, Mapping[str, Json]] = {
    "engine": {"version": "synthetic"},
    "machine": {"cpu": "synthetic", "gpu": "none", "driver": "none", "os": "none"},
    "receiver": {"commit": "0" * 40},
    "run": {"created_at": "2026-01-01T00:00:00Z"},
}


def sections() -> dict[str, dict[str, Json]]:
    whole = header.header("unity", FRAMES, FPS)
    found: dict[str, dict[str, Json]] = {}
    for name, members in whole.items():
        if isinstance(members, Mapping):
            kept = RECEIVED.get(name, {})
            found[name] = {key: value for key, value in members.items() if key not in kept}
    found["tool"] = {**found["tool"], "enabled": False}
    return found


def root(frame: int) -> tuple[float, float, float]:
    return (0.25 + 0.125 * frame, 1.0, 0.5 + 0.0625 * frame)


def ticks() -> tuple[Tick, ...]:
    first = Tick({})
    second = Tick({0: Rigid(root(1), IDENTITY)}, teleport=True)
    third = Tick({0: Rigid(root(2), IDENTITY), 3: Rigid((0.375, 0.125, 0.5), THIRD_TURN)}, reset=True)
    return (first, second, third, Tick({0: Rigid(root(3), IDENTITY)}))


def moving() -> Job:
    bones = tuple(JobBone(bone.name, bone.parent) for bone in BONES)
    return Job(sections(), "素材.vrm", skeleton.sha256(SKELETON), Tool.OFF, 1, FPS, bones, (), ticks())


def locals_at(frame: int) -> list[Affine]:
    moved = at(*root(frame))
    front = BONES[3].rest_local
    turned = tuple((*turn, row[3]) for turn, row in zip(THIRD_TURN_ROWS, front, strict=True))
    return [moved, BONES[1].rest_local, BONES[2].rest_local, turned if frame >= 2 else front]


def row(frame: int, affines: list[Affine]) -> dict[str, Json]:
    primary = arrays.of(scene.nested(affines), "<f8").tobytes()
    return {
        **scene.TICK,
        "tick": frame,
        "primary_sample": frame,
        "primary_sha256": hashlib.sha256(primary).hexdigest(),
        "outer_dt": 1.0 / FPS,
        "inner_dts": [],
        "solver_update": frame,
        "reset": frame in (0, 2),
        "teleport": frame == 1,
    }


def recording() -> Recording:
    affines = [locals_at(frame) for frame in range(FRAMES)]
    parents = [bone.parent for bone in BONES]
    world = [[list(point) for point in skeleton.positions(skeleton.world(parents, found))] for found in affines]
    turns = [
        [list(THIRD_TURN if index == 3 and frame >= 2 else IDENTITY) for index in range(4)] for frame in range(FRAMES)
    ]
    nested = [scene.nested(found) for found in affines]
    loaded = {
        "dt": arrays.of([1.0 / FPS] * FRAMES, "<f8"),
        "frame_tags": arrays.of([0.0] * FRAMES, "|u1"),
        "bones/primary": arrays.of(nested, "<f8"),
        "bones/final": arrays.of(nested, "<f8"),
        "bones/pos": arrays.of(world, "<f4"),
        "bones/rot": arrays.of(turns, "<f4"),
    }
    whole: dict[str, Json] = {"schema": "yurecheck.trace/1.0.0"}
    whole.update({name: {**members, **RECEIVED.get(name, {})} for name, members in sections().items()})
    rows = [row(frame, found) for frame, found in enumerate(affines)]
    return Recording(whole, loaded, rows, [], summary.count(loaded, rows))


def carried(points: tuple[tuple[float, float, float], ...], lift: float = 0.0) -> Values:
    frames = [
        [[x + across, y + up + lift, z + along] for across, up, along in points]
        for x, y, z in (root(frame) for frame in range(FRAMES))
    ]
    return arrays.of(frames, "<f4")


def clothed() -> Recording:
    plain = recording()
    loaded = {
        **plain.arrays,
        f"mesh/solver/{CLOTH}": carried(PATCH.rest),
        f"mesh/render/{CLOTH}": carried(PATCH.rest, LIFT_M),
        f"mesh/render/{CAPE}": carried(CAPE_POINTS),
    }
    return replace(plain, arrays=loaded, summary=summary.count(loaded, plain.ticks))


def vector_text(first_line: str, expected: Recording) -> str:
    lines = [first_line, "kind job", *(f"line {line}" for line in job.text(moving()).splitlines())]
    for name, members in RECEIVED.items():
        lines.extend((f"received {name}", *tokens.words(members)))
    lines.extend(f"expect {name} {tokens.hexed(data)}" for name, data in sorted(store.files(expected).items()))
    return "\n".join(lines) + "\n"
