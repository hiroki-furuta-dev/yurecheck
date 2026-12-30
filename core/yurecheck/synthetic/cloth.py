from collections.abc import Sequence
from dataclasses import dataclass, replace

from yurecheck.assets import skeleton
from yurecheck.assets.mesh import Mesh, Vertex
from yurecheck.assets.shell import Triangle
from yurecheck.assets.skeleton import Affine
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import deform
from yurecheck.metrics.penetration import Surface
from yurecheck.ruler import ribbon, rot, vec
from yurecheck.ruler.bone import Rigid
from yurecheck.ruler.ribbon import Distance, Ribbon
from yurecheck.synthetic import chain, header, scene
from yurecheck.synthetic.header import Engine
from yurecheck.trace import summary
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording

ID = "yrcf"
HEIGHT_M = 1.0
STILL: Vector = (0.0, 0.0, 0.0)
GRAVITY: Vector = (0.0, -9.81, 0.0)
FULL: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Sheet:
    mesh: Mesh
    constraints: tuple[Distance, ...]
    pins: tuple[int, ...]

    @property
    def points(self) -> tuple[Vector, ...]:
        return tuple(vertex.point for vertex in self.mesh.vertices)

    @property
    def surface(self) -> Surface:
        return Surface(self.points, self.mesh.triangles)


def sheet(across: int = 4, down: int = 5, spacing_m: float = 0.05, pins: Sequence[int] | None = None) -> Sheet:
    if min(across, down) < 2 or not spacing_m > 0.0:
        raise Rejected(
            f"矩形の布を作れない(横 {across}、縦 {down}、間隔 {spacing_m})。"
            "直し方: 縦横に 2 頂点以上、間隔に 0 より大きい m を渡す"
        )
    held = tuple(sorted({0, across - 1} if pins is None else set(pins)))
    if len(held) < 2 or not 0 <= held[0] <= held[-1] < across:
        raise Rejected(
            f"ピン {held} では布を留められない。直し方: 上端の頂点 0〜{across - 1} から、違う 2 点以上を選ぶ"
        )
    points: list[Vector] = [
        ((column - (across - 1) / 2.0) * spacing_m, HEIGHT_M, row * spacing_m)
        for row in range(down)
        for column in range(across)
    ]
    straight: list[tuple[int, int]] = []
    slanted: list[tuple[int, int]] = []
    triangles: list[Triangle] = []
    for here in range(across * down):
        right, below = here % across + 1 < across, here + across < across * down
        straight.extend([(here, here + 1)] if right else [])
        straight.extend([(here, here + across)] if below else [])
        if right and below:
            slanted.extend(((here, here + across + 1), (here + 1, here + across)))
            triangles.extend(((here, here + across, here + across + 1), (here, here + across + 1, here + 1)))
    constraints = tuple(
        Distance(first, second, vec.length(vec.sub(points[first], points[second])), 0.0)
        for first, second in (*straight, *slanted)
    )
    vertices = tuple(Vertex(point, (0, 0, 0, 0), FULL) for point in points)
    return Sheet(Mesh(ID, vertices, tuple(triangles)), constraints, held)


def skinned(cloth: Sheet, poses: Sequence[Sequence[Affine]]) -> list[Values]:
    placed = [skeleton.positions(skeleton.world(chain.PARENTS, list(pose))) for pose in poses]
    return [
        deform.skinned(cloth.mesh, chain.SKELETON, [Rigid(point, rot.IDENTITY) for point in points])
        for points in placed
    ]


def simulated(cloth: Sheet, frames: int, fps: int, release: int, iterations: int) -> list[Values]:
    weights = tuple(0.0 if index in cloth.pins else 1.0 for index in range(len(cloth.points)))
    falling = Ribbon(weights, cloth.constraints, GRAVITY, iterations)
    resting = replace(falling, gravity=STILL)
    pins = {index: cloth.points[index] for index in cloth.pins}
    state = ribbon.at_rest(cloth.points)
    found: list[Values] = []
    for frame in range(frames):
        state = ribbon.step(falling if frame >= release else resting, state, pins, (), 1.0 / fps)
        found.append(arrays.of([list(point) for point in state.positions], "<f8"))
    return found


def stacked(rows: Sequence[Values]) -> Values:
    return arrays.stacked([arrays.floats(row) for row in rows]).astype("<f4")


def recording(
    engine: Engine, cloth: Sheet, poses: Sequence[list[Affine]], fps: int, meshes: dict[str, Values], label: str
) -> Recording:
    frames = len(poses)
    ticks = [scene.tick_row(frame, fps, pose) for frame, pose in enumerate(poses)]
    nested = arrays.of([scene.nested(pose) for pose in poses], "<f8")
    loaded = {
        "dt": arrays.of([1.0 / fps] * frames, "<f8"),
        "frame_tags": arrays.of([0.0] * frames, "|u1"),
        "bones/primary": nested,
        "bones/final": nested,
        "bones/pos": arrays.of([scene.world(pose) for pose in poses], "<f4"),
        "bones/rot": arrays.of([[list(rot.IDENTITY)] * len(chain.PARENTS)] * frames, "<f4"),
        **meshes,
    }
    base = scene.described(engine, frames, fps, f"mesh/solver/{ID}" in meshes, 0, None, 0)
    described: dict[str, Json] = {
        **base,
        "run": {**jsonvalue.member(base, "run"), "run_id": header.digest(f"{label}/{engine}/{frames}/{fps}")},
        "counts": {**jsonvalue.member(base, "counts"), "cloth_vertices": len(cloth.points)},
    }
    return Recording(described, loaded, ticks, [], summary.count(loaded, ticks))


def rigid(engine: Engine, frames: int, fps: int, cloth: Sheet) -> Recording:
    poses = [scene.pose(frame / fps) for frame in range(frames)]
    meshes = {f"mesh/render/{ID}": stacked(skinned(cloth, poses))}
    return recording(engine, cloth, poses, fps, meshes, f"yrcf-rigid/{identity(cloth)}")


def hanging(
    engine: Engine, frames: int, fps: int, cloth: Sheet, *, release: int = 1, iterations: int = 30, late: int = 0
) -> Recording:
    poses = [scene.pose(0.0)] * frames
    solver = simulated(cloth, frames, fps, release, iterations)
    shown = [solver[max(frame - late, 0)] for frame in range(frames)]
    meshes = {f"mesh/solver/{ID}": stacked(solver), f"mesh/render/{ID}": stacked(shown)}
    label = f"yrcf-hanging/{identity(cloth)}/{release}/{iterations}/{late}"
    return recording(engine, cloth, poses, fps, meshes, label)


def identity(cloth: Sheet) -> str:
    return header.digest(repr(cloth))
