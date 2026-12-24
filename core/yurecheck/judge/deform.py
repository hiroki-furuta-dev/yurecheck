import itertools
import math
from collections.abc import Sequence

from yurecheck.assets import mesh as meshes
from yurecheck.assets import skeleton
from yurecheck.assets.mesh import Mesh
from yurecheck.assets.skeleton import Affine, Skeleton
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge.promises import unobserved
from yurecheck.judge.thresholds import Thresholds
from yurecheck.ruler import rot
from yurecheck.ruler.bone import Rigid
from yurecheck.trace.canonical import Vector
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

LINE = "P12.vertex_p99_m"
SHARE = 0.99
AXES: tuple[Vector, ...] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def placed(pose: Rigid) -> Affine:
    columns = [rot.rotate(pose.rotation, axis) for axis in AXES]
    return tuple((*(column[row] for column in columns), pose.position[row]) for row in range(3))


def undone(found: Affine) -> Affine:
    turned = [[found[column][row] for column in range(3)] for row in range(3)]
    return tuple((*line, -math.fsum(line[axis] * found[axis][3] for axis in range(3))) for line in turned)


def world_poses(trace: Trace, frame: int) -> list[Rigid]:
    both = arrays.beside(trace.arrays["bones/pos"], trace.arrays["bones/rot"])
    cells = arrays.numbers(arrays.rows(both, frame, 1))
    return [
        Rigid((x, y, z), (turn_x, turn_y, turn_z, turn_w))
        for x, y, z, turn_x, turn_y, turn_z, turn_w in itertools.batched(cells, 7)
    ]


def skinned(mesh: Mesh, bones: Skeleton, poses: Sequence[Rigid]) -> Values:
    rest = skeleton.world([bone.parent for bone in bones.bones], [bone.rest_local for bone in bones.bones])
    moves = [skeleton.compose(placed(pose), undone(home)) for pose, home in zip(poses, rest, strict=True)]
    return arrays.skinned(
        arrays.of([list(vertex.point) for vertex in mesh.vertices], "<f8"),
        arrays.of([[float(joint) for joint in vertex.joints] for vertex in mesh.vertices], "<f8"),
        arrays.of([list(vertex.weights) for vertex in mesh.vertices], "<f8"),
        arrays.of([[list(row) for row in move] for move in moves], "<f8"),
    )


def checked(trace: Trace, kind: str) -> list[int]:
    prefix = f"check/{kind}/"
    return sorted(int(name.removeprefix(prefix)) for name in trace.arrays if name.startswith(prefix))


def deform(trace: Trace, kind: str, mesh: Mesh, bones: Skeleton, lines: Thresholds) -> Judgment:
    name = f"P12 変形({mesh.name})"
    blocked = unobserved(name, [trace], ("bones/pos", "bones/rot"))
    if blocked is not None:
        return blocked
    frames = [frame for frame in checked(trace, kind) if frame < trace.manifest.frames]
    sizes = {arrays.shape(trace.arrays[f"check/{kind}/{frame}"])[0] for frame in frames}
    if sizes != {len(mesh.vertices)}:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"素材の頂点は {len(mesh.vertices)} 個だが、記録の頂点の数は {sorted(sizes) or 'なし'}。"
            "直し方: 受け口で、素材と同じ頂点を同じ順で読み戻す",
        )
    distances: list[float] = []
    blended = 0.0
    for frame in frames:
        poses = world_poses(trace, frame)
        wanted = skinned(mesh, bones, poses)
        distances.extend(arrays.apart(trace.arrays[f"check/{kind}/{frame}"], wanted))
        blended = max(blended, *arrays.apart(skinned(meshes.strongest(mesh), bones, poses), wanted))
    line = lines.value(LINE)
    if not blended > line:
        return Judgment(
            name,
            Outcome.NOT_OBSERVED,
            f"重みを混ぜた頂点の動きが {blended:.3g} m しかなく、混ぜ方の誤りを見分けられない(線は {line:.3g} m)。"
            "直し方: 重みの境で骨が曲がる動きを流す",
        )
    high = sorted(distances)[math.ceil(SHARE * len(distances)) - 1]
    detail = (
        f"{len(frames)} 刻みの頂点と LBS の差は、99 % 点 {high:.3g} m、最大 {max(distances):.3g} m(線は {line:.3g} m)"
    )
    if high > line:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{detail}。直し方: 重みの本数の設定と、頂点の座標の変換を確かめる。直らない道具は、全部の刻みの頂点を書く",
        )
    return Judgment(name, Outcome.PASS, detail)
