import math
from pathlib import Path

import pytest
from yurecheck.assets import mesh
from yurecheck.ext import arrays, jsonvalue
from yurecheck.judge import thresholds
from yurecheck.metrics import cloth as metrics
from yurecheck.ruler import vec
from yurecheck.synthetic import chain, cloth, scene
from yurecheck.synthetic.header import Engine
from yurecheck.trace import inspect, store
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Status

FPS = 60
SHEET = cloth.sheet()
RENDER, SOLVER = "mesh/render/yrcf", "mesh/solver/yrcf"


def kept(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def test_矩形の布は格子の頂点と三角形と拘束と2点のピンを持つ() -> None:
    small = cloth.sheet(3, 2, 0.5)
    assert small.points == (
        (-0.5, 1.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.5, 1.0, 0.0),
        (-0.5, 1.0, 0.5),
        (0.0, 1.0, 0.5),
        (0.5, 1.0, 0.5),
    )
    assert small.mesh.triangles == ((0, 3, 4), (0, 4, 1), (1, 4, 5), (1, 5, 2))
    assert [(found.first, found.second) for found in small.constraints] == [
        *[(0, 1), (0, 3), (1, 2), (1, 4), (2, 5), (3, 4), (4, 5)],
        *[(0, 4), (1, 3), (1, 5), (2, 4)],
    ]
    assert [found.rest for found in small.constraints] == [0.5] * 7 + [math.sqrt(0.5)] * 4
    assert small.pins == (0, 2)
    assert {vertex.joints for vertex in small.mesh.vertices} == {(0, 0, 0, 0)}
    assert mesh.problem(SHEET.mesh, len(chain.PARENTS)) is None
    assert (len(SHEET.points), len(SHEET.mesh.triangles)) == (20, 24)


def test_ピンは上端の全部にも選べる() -> None:
    assert cloth.sheet(4, 3, pins=(3, 1, 0, 2, 1)).pins == (0, 1, 2, 3)


@pytest.mark.parametrize("pins", [(), (0,), (1, 1), (0, 4), (-1, 2)])
def test_上端の2点に足りないピンと上端の外のピンは拒む(pins: tuple[int, ...]) -> None:
    with pytest.raises(Rejected, match=r"では布を留められない。直し方: 上端の頂点 0〜3 から"):
        cloth.sheet(4, 5, pins=pins)


@pytest.mark.parametrize(("across", "down", "spacing"), [(1, 5, 0.1), (4, 1, 0.1), (4, 5, 0.0), (4, 5, math.nan)])
def test_面にならない大きさの布は拒む(across: int, down: int, spacing: float) -> None:
    with pytest.raises(Rejected, match=r"矩形の布を作れない.*直し方: 縦横に 2 頂点以上"):
        cloth.sheet(across, down, spacing)


@pytest.mark.parametrize("engine", ["unity", "unreal"])
def test_物理を切った布は根の動きだけに剛体で付いていく(engine: Engine, tmp_path: Path) -> None:
    trace = kept(tmp_path, cloth.rigid(engine, 30, FPS, SHEET))
    assert trace.status is Status.ESTABLISHED
    assert not trace.manifest.tool_enabled
    assert SOLVER not in trace.arrays
    wanted: list[list[list[float]]] = []
    for frame in range(30):
        shift: Vector = (scene.SWAY_M * math.sin(2.0 * math.pi * frame / FPS), 0.0, 0.0)
        wanted.append([list(vec.add(point, shift)) for point in SHEET.points])
    assert arrays.gap(trace.arrays[RENDER], arrays.of(wanted, "<f8"))[0] < 1e-6
    assert metrics.strain(SHEET.surface, trace.arrays[RENDER]).value < 1e-5


def test_物理を切った布の頂点は両エンジンの目録でビット一致する() -> None:
    first, second = (cloth.rigid(engine, 10, FPS, SHEET).arrays[RENDER] for engine in ("unity", "unreal"))
    assert arrays.same_bits(first, second)


def test_垂れる布は粒子と表示の両方を書き計測が成立する(tmp_path: Path) -> None:
    trace = kept(tmp_path, cloth.hanging("unity", 20, FPS, SHEET))
    assert trace.status is Status.ESTABLISHED
    assert trace.manifest.tool_enabled
    assert trace.manifest.output_delay_ticks == 0
    assert jsonvalue.member(trace.manifest.raw, "repeat")["index"] == 0
    assert jsonvalue.member(trace.manifest.raw, "counts")["cloth_vertices"] == 20
    assert arrays.shape(trace.arrays[SOLVER]) == (20, 20, 3)
    assert arrays.same_bits(trace.arrays[SOLVER], trace.arrays[RENDER])
    pinned = arrays.columns(trace.arrays[RENDER], SHEET.pins)
    assert arrays.steps(pinned) == (0.0,) * 20
    assert arrays.path(trace.arrays[RENDER], 18)[-1][1] < cloth.HEIGHT_M - 0.05


@pytest.mark.parametrize("release", [1, 4])
def test_重力をかけた刻みに応答が始まる_遅れは0フレーム(release: int) -> None:
    found = cloth.hanging("unity", 8, FPS, SHEET, release=release)
    assert metrics.onset(found.arrays[SOLVER], 1e-4) == release
    assert metrics.onset(found.arrays[RENDER], 1e-4) == release
    fallen = arrays.path(found.arrays[RENDER], 18)[release][1]
    assert fallen == pytest.approx(cloth.HEIGHT_M - 9.81 / FPS**2, abs=1e-4)


def test_1フレーム遅らせた表示は応答も1フレーム遅れる_負の対照() -> None:
    found = cloth.hanging("unity", 8, FPS, SHEET, release=3, late=1)
    assert metrics.onset(found.arrays[SOLVER], 1e-4) == 3
    assert metrics.onset(found.arrays[RENDER], 1e-4) == 4


def test_重力をかけない布は1ビットも動かず応答が無い() -> None:
    found = cloth.hanging("unity", 5, FPS, SHEET, release=5)
    assert metrics.onset(found.arrays[RENDER], 0.0) is None


def test_入力の違う実行は別のrun_idを持つ(tmp_path: Path) -> None:
    runs = [
        cloth.rigid("unity", 3, FPS, SHEET),
        cloth.hanging("unity", 3, FPS, SHEET),
        cloth.hanging("unity", 3, FPS, SHEET, late=1),
        cloth.hanging("unreal", 3, FPS, SHEET),
        cloth.hanging("unity", 3, FPS, cloth.sheet(4, 5, 0.06)),
    ]
    ids = {kept(tmp_path / str(index), run).manifest.run_id for index, run in enumerate(runs)}
    assert len(ids) == len(runs)
