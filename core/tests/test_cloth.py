import ast
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ext import arrays, cloth_ops
from yurecheck.ext.arrays import Values
from yurecheck.judge import cloth as judge
from yurecheck.judge import thresholds
from yurecheck.metrics import cloth
from yurecheck.metrics.cloth import Norm
from yurecheck.metrics.penetration import Surface
from yurecheck.synthetic import cloth as fixture
from yurecheck.trace import manifest, store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Outcome

CORE = manifest.SCHEMAS.parent / "core"
LINES = thresholds.load()
SHEET = fixture.sheet()
HANGING = fixture.hanging("unity", 12, 60, SHEET)
RENDER, SOLVER = "mesh/render/yrcf", "mesh/solver/yrcf"
SQUARE = Surface(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)), ((0, 1, 2), (0, 2, 3)))
FLAT = [list(point) for point in SQUARE.rest]


def moved(*frames: list[list[float]]) -> Values:
    return arrays.of(list(frames), "<f4")


def kept(directory: Path, recording: Recording, **meshes: Values | None) -> Trace:
    given = {f"mesh/{kind}/yrcf": values for kind, values in meshes.items()}
    loaded = {name: values for name, values in {**recording.arrays, **given}.items() if values is not None}
    store.write(directory, replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks)))
    return store.read(directory)


def test_辺の伸び率の最大を刻みと頂点の組で返す_縮みは数えない() -> None:
    pulled = [*FLAT[:1], [1.25, 0.0, 0.0], *FLAT[2:]]
    shrunk = [[0.25 * part for part in point] for point in FLAT]
    found = cloth.strain(SQUARE, moved(FLAT, shrunk, pulled))
    assert (found.value, found.frame, found.edge) == (0.25, 2, (0, 1))
    assert cloth.strain(SQUARE, moved(FLAT)).value == pytest.approx(0.0, abs=1e-6)
    assert cloth.edges(SQUARE) == [(0, 1), (0, 2), (0, 3), (1, 2), (2, 3)]


def test_囲む箱の対角の倍率は最大の刻みで返す() -> None:
    doubled = [[2.0 * part for part in point] for point in FLAT]
    tall = [*FLAT[:3], [0.0, 1.0, math.sqrt(2.0)]]
    found = cloth.bbox_growth(SQUARE, moved(FLAT, tall, doubled, FLAT))
    assert found.ratio == pytest.approx(2.0, rel=1e-6)
    assert found.frame == 2
    assert cloth.bbox_growth(SQUARE, moved(FLAT, tall)).ratio == pytest.approx(math.sqrt(2.0), rel=1e-6)


@pytest.mark.parametrize("measure", [cloth.strain, cloth.bbox_growth])
@pytest.mark.parametrize(
    ("frames", "reason"),
    [
        (moved([*FLAT[:3], [math.nan, 0.0, 0.0]]), "有限でない値がある"),
        (moved([*FLAT[:3], [0.0, math.inf, 0.0]]), "有限でない値がある"),
        (moved(FLAT[:3]), "素材の 4 頂点と違う"),
        (arrays.of(FLAT, "<f4"), "測れない"),
        (arrays.rows(moved(FLAT), 0, 0), r"形が \(0, 4, 3\) で、測れない"),
    ],
)
def test_布の伸びは非有限と形の違う頂点を拒む(
    measure: Callable[[Surface, Values], object], frames: Values, reason: str
) -> None:
    with pytest.raises(Rejected, match=rf"{reason}.*直し方: "):
        measure(SQUARE, frames)


def test_伸びを割れない素材は拒む_0で割った値を答えにしない() -> None:
    same = Surface(((1.0, 1.0, 1.0),) * 3, ((0, 1, 2),))
    frames = moved([[1.0, 1.0, 1.0]] * 3)
    with pytest.raises(Rejected, match="長さ 0 の辺"):
        cloth.strain(same, frames)
    with pytest.raises(Rejected, match="対角が 0"):
        cloth.bbox_growth(same, frames)
    with pytest.raises(Rejected, match="三角形が無く"):
        cloth.strain(replace(SQUARE, triangles=()), moved(FLAT))
    with pytest.raises(Rejected, match="素材の布の頂点に有限でない値"):
        cloth.strain(replace(SQUARE, rest=(*SQUARE.rest[:3], (math.inf, 0.0, 0.0))), moved(FLAT))


def test_布の伸びの判定は許容の伸びと余裕の和を線にする(tmp_path: Path) -> None:
    trace = kept(tmp_path, HANGING)
    value = cloth.strain(SHEET.surface, trace.arrays[RENDER]).value
    margin = LINES.value(judge.MARGIN)
    assert (margin, value > 0.0) == (0.01, True)
    passed = judge.stretch(trace, "yrcf", SHEET.surface, value - margin + 1e-6, LINES)
    assert (passed.outcome, passed.name) == (Outcome.PASS, "層① 布の伸び(yrcf)")
    failed = judge.stretch(trace, "yrcf", SHEET.surface, value - margin - 1e-6, LINES)
    assert failed.outcome is Outcome.FAIL
    edge = cloth.strain(SHEET.surface, trace.arrays[RENDER]).edge
    assert f"の頂点 {edge[0]} と {edge[1]})" in failed.detail
    assert "直し方: 布の伸びの拘束の強さ" in failed.detail


def test_布の箱が線より大きくなれば伸びを許す布でも不合格(tmp_path: Path) -> None:
    large = arrays.of([[[3.0 * part for part in point] for point in SHEET.points]] * 12, "<f4")
    trace = kept(tmp_path, HANGING, render=large)
    found = judge.stretch(trace, "yrcf", SHEET.surface, 10.0, LINES)
    assert found.outcome is Outcome.FAIL
    assert "対角は最大 3 倍(線は 2.15 倍" in found.detail


def test_粒子と表示が同じなら差は0で合格する(tmp_path: Path) -> None:
    trace = kept(tmp_path, HANGING)
    found = cloth.match(trace.arrays[SOLVER], trace.arrays[RENDER])
    assert (found.gap.high_m, found.gap.most_m, found.shift) == (0.0, 0.0, 0)
    assert judge.particles(trace, "yrcf", LINES).outcome is Outcome.PASS


@pytest.mark.parametrize(("late", "text"), [(1, "表示が粒子より 1 刻み遅れて"), (2, "表示が粒子より 2 刻み遅れて")])
def test_遅れた表示は不合格になり刻みの数を言い当てる_負の対照(late: int, text: str, tmp_path: Path) -> None:
    trace = kept(tmp_path, fixture.hanging("unity", 12, 60, SHEET, late=late))
    found = cloth.match(trace.arrays[SOLVER], trace.arrays[RENDER])
    assert (found.shift, found.shifted.most_m) == (late, 0.0)
    judged = judge.particles(trace, "yrcf", LINES)
    assert judged.outcome is Outcome.FAIL
    assert text in judged.detail


def test_表示が1刻み進んでいる取り違えも向きを付けて見つける(tmp_path: Path) -> None:
    late = fixture.hanging("unity", 12, 60, SHEET, late=1).arrays[RENDER]
    trace = kept(tmp_path, HANGING, solver=late)
    judged = judge.particles(trace, "yrcf", LINES)
    assert judged.outcome is Outcome.FAIL
    assert "表示が粒子より 1 刻み進んで" in judged.detail


@pytest.mark.parametrize("late", [0, 1])
def test_座標のずれは刻みのずれと言わない_遅れだけでは説明できない差も同じ(late: int, tmp_path: Path) -> None:
    shifted = arrays.floats(fixture.hanging("unity", 12, 60, SHEET, late=late).arrays[RENDER]) + 0.01
    assert cloth.match(HANGING.arrays[SOLVER], shifted).shift == late
    trace = kept(tmp_path, HANGING, render=shifted.astype("<f4"))
    judged = judge.particles(trace, "yrcf", LINES)
    assert judged.outcome is Outcome.FAIL
    assert "刻み遅れて" not in judged.detail
    assert "刻み進んで" not in judged.detail
    assert "座標の変換" in judged.detail


def test_1頂点だけの取り違えは99パーセント点に出なくても最大で見つける(tmp_path: Path) -> None:
    broken = arrays.floats(HANGING.arrays[RENDER])
    broken[7, 13, 2] += 0.005
    trace = kept(tmp_path, HANGING, render=broken.astype("<f4"))
    found = cloth.match(trace.arrays[SOLVER], trace.arrays[RENDER]).gap
    assert (found.high_m, found.frame, found.vertex) == (0.0, 7, 13)
    assert found.most_m == pytest.approx(0.005, abs=1e-6)
    assert judge.particles(trace, "yrcf", LINES).outcome is Outcome.FAIL


@pytest.mark.parametrize("missing", ["solver", "render"])
def test_片方の頂点が無い実行は未観測_もう片方で代用しない(missing: str, tmp_path: Path) -> None:
    trace = kept(tmp_path, HANGING, **{missing: None})
    judged = judge.particles(trace, "yrcf", LINES)
    assert judged.outcome is Outcome.NOT_OBSERVED
    assert f"配列 mesh/{missing}/yrcf が無い" in judged.detail


def test_計測不成立の実行と表示の無い実行は布の伸びも未観測(tmp_path: Path) -> None:
    trace = kept(tmp_path / "whole", HANGING)
    broken = replace(trace, findings=(Finding("tick-gap", "tick.jsonl:1", "抜け"),))
    assert judge.stretch(broken, "yrcf", SHEET.surface, 1.0, LINES).outcome is Outcome.NOT_OBSERVED
    absent = kept(tmp_path / "absent", HANGING, render=None)
    assert judge.stretch(absent, "yrcf", SHEET.surface, 1.0, LINES).outcome is Outcome.NOT_OBSERVED


@pytest.mark.parametrize("frames", [1, 5])
def test_動かない布では1刻みのずれを見分けられないので未観測(frames: int, tmp_path: Path) -> None:
    trace = kept(tmp_path, fixture.hanging("unity", frames, 60, SHEET, release=frames))
    judged = judge.particles(trace, "yrcf", LINES)
    assert judged.outcome is Outcome.NOT_OBSERVED
    assert "1刻みのずれを見分けられない" in judged.detail


def test_粒子と表示の頂点の数が違えば照合を拒む() -> None:
    fewer = arrays.columns(HANGING.arrays[SOLVER], (0, 1, 2))
    with pytest.raises(Rejected, match=r"頂点ごとに照合できない。直し方: 粒子と表示の頂点が1対1"):
        cloth.match(fewer, HANGING.arrays[RENDER])


def test_99パーセント点は小さい順で99パーセントに届く最初の値() -> None:
    values = arrays.floats(
        arrays.of([[float(100 - 10 * row - cell) for cell in range(10)] for row in range(10)], "<f8")
    )
    assert cloth_ops.high(values, 0.99) == 99.0
    assert cloth_ops.high(values, 0.5) == 50.0


def test_粒子の動く量は隣の刻みとの差で測る() -> None:
    walk = arrays.of([[[0.0, 0.0, 0.0]], [[1.0, 0.0, 0.0]], [[4.0, 0.0, 0.0]]], "<f8")
    motion = cloth.match(walk, walk).motion
    assert motion is not None
    assert (motion.most_m, motion.frame, motion.vertex) == (3.0, 2, 0)
    assert cloth.match(arrays.rows(walk, 0, 1), arrays.rows(walk, 0, 1)).motion is None


def test_粒子と表示の照合と応答の刻みは有限でない頂点を拒む() -> None:
    broken = moved([[math.nan, 0.0, 0.0]])
    fine = moved([[0.0, 0.0, 0.0]])
    with pytest.raises(Rejected, match="粒子の頂点に有限でない値"):
        cloth.match(broken, fine)
    with pytest.raises(Rejected, match="表示の頂点に有限でない値"):
        cloth.match(fine, broken)
    with pytest.raises(Rejected, match="布の頂点に有限でない値"):
        cloth.onset(broken, 0.0)


@pytest.mark.parametrize(("norm", "first", "last"), [(Norm.L1, 7.0, 0.0), (Norm.L2, 5.0, 0.0)])
def test_Chamfer距離は最も近い点までの距離の両向きの平均で部位の長さの比も出す(
    norm: Norm, first: float, last: float
) -> None:
    one = arrays.of([[[0.0, 0.0, 0.0]], [[1.0, 1.0, 1.0]]], "<f8")
    other = arrays.of([[[3.0, 4.0, 0.0]], [[1.0, 1.0, 1.0]]], "<f8")
    found = cloth.chamfer(one, other, 2.0, norm)
    assert found.each_m == (first, last)
    assert (found.mean_m, found.most_m, found.frame) == (first / 2.0, first, 0)
    assert (found.mean_ratio, found.most_ratio, found.length_m) == (first / 4.0, first / 2.0, 2.0)
    assert found.norm is norm


def test_Chamfer距離は片側にしか無い点を反対向きで数える_頂点の数と順は違ってよい() -> None:
    one = arrays.of([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]], "<f8")
    more = arrays.of([[[1.0, 0.0, 0.0], [5.0, 0.0, 0.0], [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]], "<f8")
    assert cloth.chamfer(one, more, 1.0).each_m == (0.5,)
    assert cloth.chamfer(more, one, 1.0).each_m == (0.5,)
    assert cloth.chamfer(more, one, 1.0).norm is Norm.L1


def test_Chamfer距離は分けて計算しても同じ値になる(monkeypatch: pytest.MonkeyPatch) -> None:
    solver = HANGING.arrays[SOLVER]
    other = fixture.hanging("unity", 12, 60, fixture.sheet(5, 6, 0.04)).arrays[RENDER]
    whole = cloth.chamfer(solver, other, 0.2)
    assert whole.most_m > 0.0
    for pairs in (70, 1):
        monkeypatch.setattr(cloth_ops, "PAIRS", pairs)
        assert cloth.chamfer(solver, other, 0.2) == whole


@pytest.mark.parametrize("length", [0.0, -1.0, math.nan, math.inf])
def test_Chamfer距離は部位の長さで割れなければ拒む(length: float) -> None:
    with pytest.raises(Rejected, match=r"部位の長さが .*直し方: 固定端から自由端"):
        cloth.chamfer(moved(FLAT), moved(FLAT), length)


def test_Chamfer距離は刻みの数の違いと非有限と空の布を拒む() -> None:
    with pytest.raises(Rejected, match=r"刻みの数が違う\(1 と 2\)"):
        cloth.chamfer(moved(FLAT), moved(FLAT, FLAT), 1.0)
    with pytest.raises(Rejected, match="2つ目の布の頂点に有限でない値"):
        cloth.chamfer(moved(FLAT), moved([[math.nan, 0.0, 0.0]]), 1.0)
    with pytest.raises(Rejected, match="1つ目の布の頂点の形"):
        cloth.chamfer(arrays.columns(moved(FLAT), ()), moved(FLAT), 1.0)


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.startswith("yurecheck.")}


@pytest.mark.parametrize("start", ["yurecheck.metrics.cloth", "yurecheck.judge.cloth"])
def test_布の指標と判定は間接にも物差しを読み込まない_揺れの正はエンジンの実装だから(start: str) -> None:
    seen: set[str] = set()
    waiting = {start}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert "yurecheck.ext.cloth_ops" in seen
    assert not [name for name in seen if name.startswith("yurecheck.ruler")]
