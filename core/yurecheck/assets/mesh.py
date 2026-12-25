import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from yurecheck.trace.canonical import Vector

INFLUENCES = 4
SIDES = ((-1.0, -1.0), (0.0, -1.0), (1.0, -1.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (-1.0, 1.0), (-1.0, 0.0))
SUM_SLACK = 1e-6

type Joints = tuple[int, int, int, int]
type Weights = tuple[float, float, float, float]


@dataclass(frozen=True)
class Vertex:
    point: Vector
    joints: Joints
    weights: Weights


@dataclass(frozen=True)
class Mesh:
    name: str
    vertices: tuple[Vertex, ...]
    triangles: tuple[tuple[int, int, int], ...]
    offset: Vector = (0.0, 0.0, 0.0)
    scale: float = 1.0


def problem(mesh: Mesh, bones: int) -> str | None:
    used = {corner for triangle in mesh.triangles for corner in triangle}
    if used != set(range(len(mesh.vertices))):
        return "三角形に使われない頂点か、無い頂点の番号がある。直し方: 全部の頂点を、どれかの三角形で使う"
    if any(not 0 <= joint < bones for vertex in mesh.vertices for joint in vertex.joints):
        return f"頂点の骨の番号が 0〜{bones - 1} の外にある。直し方: 骨格の定義にある番号を書く"
    if any(min(vertex.weights) < 0.0 or abs(math.fsum(vertex.weights) - 1.0) > SUM_SLACK for vertex in mesh.vertices):
        return "頂点の重みが負か、合計が 1 でない。直し方: 重みを 0 以上にし、合計を 1 にそろえる"
    return None


def strongest(mesh: Mesh) -> Mesh:
    def only(vertex: Vertex) -> Vertex:
        joint = vertex.joints[max(range(INFLUENCES), key=lambda place: vertex.weights[place])]
        return Vertex(vertex.point, (joint, joint, joint, joint), (1.0, 0.0, 0.0, 0.0))

    return replace(mesh, vertices=tuple(map(only, mesh.vertices)))


def capped(mesh: Mesh) -> Mesh:
    around = len(SIDES)
    last = len(mesh.vertices) - around
    lids = [
        triangle
        for side in range(1, around - 1)
        for triangle in ((0, side + 1, side), (last, last + side, last + side + 1))
    ]
    return replace(mesh, triangles=(*mesh.triangles, *lids))


def flipped(mesh: Mesh) -> Mesh:
    return replace(mesh, triangles=tuple((first, third, second) for first, second, third in mesh.triangles))


def tube(name: str, centers: Sequence[Vector], half: Vector, rings: Sequence[tuple[Joints, Weights]]) -> Mesh:
    axes = [axis for axis in range(3) if half[axis] != 0.0]
    vertices: list[Vertex] = []
    for center, (joints, weights) in zip(centers, rings, strict=True):
        for side in SIDES:
            point = list(center)
            for axis, reach in zip(axes, side, strict=True):
                point[axis] += half[axis] * reach
            vertices.append(Vertex((point[0], point[1], point[2]), joints, weights))
    around = len(SIDES)
    triangles: list[tuple[int, int, int]] = []
    for ring in range(len(centers) - 1):
        for side_index in range(around):
            here, beside = ring * around + side_index, ring * around + (side_index + 1) % around
            triangles.extend(((here, beside, here + around), (beside, beside + around, here + around)))
    return Mesh(name, tuple(vertices), tuple(triangles))
