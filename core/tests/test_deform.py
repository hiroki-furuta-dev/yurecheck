import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.assets import mesh, skeleton
from yurecheck.assets.mesh import Mesh, Vertex
from yurecheck.engine import suite
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge import deform, thresholds
from yurecheck.ruler import bone, rot
from yurecheck.ruler.bone import Rigid
from yurecheck.synthetic import dress, humanoid, player
from yurecheck.trace import store, summary
from yurecheck.trace.canonical import Vector
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Outcome

LINES = thresholds.load()
FRAMES = (0, 20, 40)
REST = skeleton.rest_positions(humanoid.SKELETON)
CASES = {entry.name: entry for entry in suite.cases()}


def by_hand(found: Mesh, poses: list[Rigid]) -> Values:
    points: list[list[float]] = []
    for vertex in found.vertices:
        total = [0.0, 0.0, 0.0]
        for joint, weight in zip(vertex.joints, vertex.weights, strict=True):
            arm = skeleton.minus(vertex.point, REST[joint])
            turned = rot.rotate(poses[joint].rotation, arm)
            for axis in range(3):
                total[axis] += weight * (turned[axis] + poses[joint].position[axis])
        points.append(total)
    return arrays.of(points, "<f4")


def flowed(name: str) -> Recording:
    return player.simulated(CASES[name].job, player.spring_of(CASES[name]))


SWAYED = flowed("univrm-sway-0")


def traced(directory: Path, recording: Recording, change: Callable[[Values], Values], frames: tuple[int, ...]) -> Trace:
    store.write(directory / "plain", recording)
    plain = store.read(directory / "plain")
    checks = {
        f"check/spring/{frame}": change(by_hand(dress.SPRING, deform.world_poses(plain, frame))) for frame in frames
    }
    loaded = {**recording.arrays, **checks}
    store.write(
        directory / "checked", replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))
    )
    return store.read(directory / "checked")


def same(values: Values) -> Values:
    return values


def test_手で計算した頂点と同じ記録は合格し差を出す(tmp_path: Path) -> None:
    trace = traced(tmp_path, SWAYED, same, FRAMES)
    assert deform.checked(trace, "spring") == [0, 20, 40]
    found = deform.deform(trace, "spring", dress.SPRING, humanoid.SKELETON, LINES)
    assert found.outcome is Outcome.PASS
    assert found.name == "P12 変形(mesh_spring)"
    assert found.detail.startswith("3 刻みの頂点と LBS の差は、99 % 点 ")
    assert found.detail.endswith("(線は 0.001 m)")


def moved(values: Values, count: int, amount: float) -> Values:
    changed = arrays.floats(values)
    changed[:count, 1] += amount
    return changed.astype(np.float32)


def mirrored(values: Values) -> Values:
    changed = arrays.floats(values)
    changed[:, 0] *= -1.0
    return changed.astype(np.float32)


@pytest.mark.parametrize(
    ("count", "amount", "outcome"),
    [
        (32, 0.0009, Outcome.PASS),
        (32, 0.0011, Outcome.FAIL),
        (1, 0.5, Outcome.FAIL),
        (32, math.nan, Outcome.FAIL),
    ],
)
def test_頂点の差の99パーセント点が線を超えれば不合格(
    tmp_path: Path, count: int, amount: float, outcome: Outcome
) -> None:
    trace = traced(tmp_path, SWAYED, lambda values: moved(values, count, amount), FRAMES)
    assert deform.deform(trace, "spring", dress.SPRING, humanoid.SKELETON, LINES).outcome is outcome


def test_重みを1本に減らした変形と左右の反転は不合格_道具の設定と座標の誤りを見つける(tmp_path: Path) -> None:
    store.write(tmp_path / "plain", SWAYED)
    plain = store.read(tmp_path / "plain")
    few = {frame: by_hand(mesh.strongest(dress.SPRING), deform.world_poses(plain, frame)) for frame in FRAMES}
    order = iter(FRAMES)
    fewer = traced(tmp_path / "few", SWAYED, lambda _: few[next(order)], FRAMES)
    flipped = traced(tmp_path / "flip", SWAYED, mirrored, FRAMES)
    for trace in (fewer, flipped):
        found = deform.deform(trace, "spring", dress.SPRING, humanoid.SKELETON, LINES)
        assert found.outcome is Outcome.FAIL
        assert "直し方: 重みの本数の設定と、頂点の座標の変換を確かめる" in found.detail


def test_骨が曲がらない動きでは変形を合格にしない_混ぜ方を見ていない一致を数えない(tmp_path: Path) -> None:
    trace = traced(tmp_path, flowed("univrm-still"), same, FRAMES)
    found = deform.deform(trace, "spring", dress.SPRING, humanoid.SKELETON, LINES)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert "混ぜ方の誤りを見分けられない" in found.detail


def test_頂点の記録が無いか数が違えば未観測(tmp_path: Path) -> None:
    none = traced(tmp_path / "none", SWAYED, same, ())
    fewer = traced(tmp_path / "few", SWAYED, lambda values: values[:-1], FRAMES)
    outside = traced(tmp_path / "outside", SWAYED, same, (20,))
    gone = replace(outside, arrays={**outside.arrays, "check/spring/60": outside.arrays["check/spring/20"][:-1]})
    for trace, problem in ((none, "記録の頂点の数は なし"), (fewer, "記録の頂点の数は [31]")):
        found = deform.deform(trace, "spring", dress.SPRING, humanoid.SKELETON, LINES)
        assert found.outcome is Outcome.NOT_OBSERVED
        assert problem in found.detail
    assert deform.deform(gone, "spring", dress.SPRING, humanoid.SKELETON, LINES).outcome is Outcome.PASS
    lost = replace(outside, arrays={})
    assert deform.deform(lost, "spring", dress.SPRING, humanoid.SKELETON, LINES).outcome is Outcome.NOT_OBSERVED


def test_変形の計算は回した骨に頂点を付けて回す() -> None:
    half = math.sqrt(0.5)
    bent = [Rigid(point, rot.IDENTITY) for point in REST]
    bent[20] = Rigid((1.0, 2.0, 3.0), (0.0, half, 0.0, half))
    point = (REST[20][0], REST[20][1], REST[20][2] - 0.5)
    corner: Vector = (point[0], point[1], point[2])
    single = Mesh("one", (Vertex(corner, (20, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),), ())
    halves = Mesh("two", (Vertex(corner, (20, 0, 0, 0), (0.5, 0.5, 0.0, 0.0)),), ())
    turned = arrays.numbers(deform.skinned(single, humanoid.SKELETON, bent))
    assert turned == pytest.approx((0.5, 2.0, 3.0))
    mixed = arrays.numbers(deform.skinned(halves, humanoid.SKELETON, bent))
    assert mixed == pytest.approx([(one + other) / 2.0 for one, other in zip((0.5, 2.0, 3.0), corner, strict=True)])


def test_骨の姿勢は刻みの行から順に読み素材と数が違えば計算しない(tmp_path: Path) -> None:
    trace = traced(tmp_path, SWAYED, same, ())
    poses = deform.world_poses(trace, 20)
    assert len(poses) == len(humanoid.BONES)
    points, turns = (arrays.numbers(arrays.rows(SWAYED.arrays[name], 20, 1)) for name in ("bones/pos", "bones/rot"))
    assert tuple(value for pose in poses for value in pose.position) == points
    assert tuple(value for pose in poses for value in pose.rotation) == turns
    with pytest.raises(ValueError, match="zip"):
        deform.skinned(dress.SPRING, humanoid.SKELETON, poses[:-1])


def test_剛体の変換を戻すと元の位置になる() -> None:
    pose = bone.affine(Rigid((1.0, -2.0, 0.5), (0.5, 0.5, 0.5, 0.5)))
    back = skeleton.compose(deform.undone(pose), pose)
    assert len(deform.undone(pose)) == 3
    assert [value for row in back for value in row] == pytest.approx([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0])


def test_変形の線は仮の状態で台帳にある() -> None:
    entry = LINES.entries[deform.LINE]
    assert (entry.value, entry.unit, entry.state) == (0.001, "m", thresholds.State.PROVISIONAL)
