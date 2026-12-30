import ast
import json
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets.skeleton import Affine, Bone
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.report import repro
from yurecheck.report.repro import Failure, Margins, Record, ReproCase
from yurecheck.synthetic import chain, scene
from yurecheck.synthetic.chain import at
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

CORE = Path(__file__).resolve().parents[1]
FRAMES = 100
FAILURE = Failure(50, 52, (5,), "骨の伸び")
KEPT = (0, 4, 5)


def traced(directory: Path, frames: int = FRAMES, teleport: int | None = 40) -> Trace:
    made = scene.recording("unity", frames, 60, teleport_tick=teleport)
    dt = arrays.of([1.0 / 60.0 + 0.001 * (tick % 3) for tick in range(frames)], "<f8")
    marks = arrays.of([float(Tag.IDLE if tick < 45 else Tag.MOVE) for tick in range(frames)], "|u1")
    store.write(directory, replace(made, arrays={**made.arrays, "dt": dt, "frame_tags": marks}))
    return store.read(directory)


def record(directory: Path) -> Record:
    return repro.traced(traced(directory), chain.SKELETON.bones)


def test_壊れた刻みの前後だけを切り出し_時刻と印と瞬間移動は元のまま残す(tmp_path: Path) -> None:
    trace = traced(tmp_path)
    case = repro.cut(repro.traced(trace, chain.SKELETON.bones), FAILURE)
    dt = arrays.numbers(trace.arrays["dt"])
    assert (case.start_tick, case.end_tick, case.source_ticks) == (20, 67, FRAMES)
    assert case.dt == dt[20:68]
    assert len(set(case.dt)) == 3
    assert case.times[0] == pytest.approx(math.fsum(dt[:21]))
    assert case.marks == (Tag.IDLE,) * 25 + (Tag.MOVE,) * 23
    assert [tick + 20 for tick, jumped in enumerate(case.teleport) if jumped] == [40]
    assert not any(case.reset)
    assert case.source == trace.manifest.run_id
    assert case.settings == trace.manifest.raw["config"]


def test_壊れた骨と祖先だけを残し_姿勢と位置は元の値のまま(tmp_path: Path) -> None:
    trace = traced(tmp_path)
    case = repro.cut(repro.traced(trace, chain.SKELETON.bones), FAILURE)
    assert tuple(entry.index for entry in case.bones) == KEPT
    assert [entry.bone for entry in case.bones] == [chain.SKELETON.bones[index] for index in KEPT]
    for place, tick in ((0, 20), (30, 50), (47, 67)):
        poses = arrays.columns(arrays.rows(trace.arrays["bones/primary"], tick, 1), KEPT)
        spots = arrays.columns(arrays.rows(trace.arrays["bones/pos"], tick, 1), KEPT)
        assert tuple(cell for found in case.primary[place] for row in found for cell in row) == arrays.numbers(poses)
        assert tuple(cell for point in case.observed[place] if point for cell in point) == arrays.numbers(spots)
    with_driver = repro.cut(repro.traced(trace, chain.SKELETON.bones), FAILURE, drivers=(2,))
    assert tuple(entry.index for entry in with_driver.bones) == (0, 2, 4, 5)


@pytest.mark.parametrize(
    ("first", "last", "margins", "wanted"),
    [
        (0, 0, Margins(), (0, 15)),
        (99, 99, Margins(), (69, 99)),
        (0, 99, Margins(), (0, 99)),
        (50, 50, Margins(0, 0), (50, 50)),
        (50, 60, Margins(3, 2), (47, 62)),
    ],
)
def test_余裕の刻みは記録の範囲で止める(
    tmp_path: Path, first: int, last: int, margins: Margins, wanted: tuple[int, int]
) -> None:
    case = repro.cut(record(tmp_path), replace(FAILURE, first_tick=first, last_tick=last), margins)
    assert (case.start_tick, case.end_tick) == wanted
    assert len(case.primary) == wanted[1] - wanted[0] + 1


@pytest.mark.parametrize(
    ("failure", "why"),
    [
        (replace(FAILURE, first_tick=-1), "外"),
        (replace(FAILURE, last_tick=100), "外"),
        (replace(FAILURE, first_tick=53), "外"),
        (replace(FAILURE, bones=(7,)), "骨の番号 7"),
        (replace(FAILURE, bones=(-1,)), "骨の番号 -1"),
        (replace(FAILURE, bones=()), "壊れた骨の番号が無い"),
    ],
)
def test_範囲の外の刻みと骨は拒む(tmp_path: Path, failure: Failure, why: str) -> None:
    with pytest.raises(Rejected, match=f"{why}.*直し方: "):
        repro.cut(record(tmp_path), failure)
    with pytest.raises(Rejected, match="負の数がある"):
        Margins(-1, 0)


def test_JSONに往復しても全部の値が一致し_有限でない位置は欠けとして残る(tmp_path: Path) -> None:
    made = record(tmp_path / "run")
    lost = made.observed.copy()
    lost[51, 5, 1] = math.nan
    case = repro.cut(replace(made, observed=lost), FAILURE)
    assert [(tick, bone) for tick, row in enumerate(case.observed) for bone, at_ in enumerate(row) if at_ is None] == [
        (31, 2)
    ]
    path = tmp_path / "out" / "case.json"
    repro.write(path, case)
    assert repro.read(path) == case
    assert path.read_text(encoding="utf-8") == repro.text(repro.read(path))
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == "yurecheck.repro/1.0.0"


BONES = (Bone("root", -1, at(0.0, 1.0, 0.0), "hips"), Bone("hair", 0, at(0.0, 0.1, 0.0), None))
TIMES = (0.25, 0.3, 0.41, 0.5)


def poses(count: int = 4) -> list[list[Affine]]:
    return [[at(0.1 * tick, 1.0, 1.0 / 3.0), at(0.0, 0.1, 0.0)] for tick in range(count)]


def test_外部の記録から_不均一な時刻と設定を保って作れる() -> None:
    settings: dict[str, Json] = {"stiffness": 0.1, "nested": {"on": True, "names": ["a", None]}}
    marks = (Tag.IDLE, Tag.MOVE, Tag.MOVE, Tag.SETTLE)
    found = repro.external("本番", BONES, poses(), TIMES, settings, marks=marks)
    case = repro.cut(found, Failure(2, 2, (1,), "はみ出し"), Margins(1, 1))
    settings["stiffness"] = 9.0
    assert (case.source, case.times, case.marks) == ("本番", TIMES[1:], marks[1:])
    assert case.dt == (0.3 - 0.25, 0.41 - 0.3, 0.5 - 0.41)
    assert case.primary == tuple(tuple(row) for row in poses()[1:])
    assert case.observed == ((None, None),) * 3
    assert case.settings == {"stiffness": 0.1, "nested": {"on": True, "names": ["a", None]}}
    assert repro.load(repro.text(case)) == case
    assert found.dt[0] == 0.0
    placed = [[(0.0, float(tick), 0.0), (1.0, 0.0, 0.0)] for tick in range(4)]
    seen = repro.cut(repro.external("本番", BONES, poses(), TIMES, {}, placed), Failure(3, 3, (0,), ""), Margins(0, 0))
    assert seen.observed == (((0.0, 3.0, 0.0),),)


@pytest.mark.parametrize(
    ("build", "why"),
    [
        (lambda: repro.external("x", BONES, poses(3), TIMES, {}), "そろわない"),
        (lambda: repro.external("x", BONES[:1], poses(), TIMES, {}), "そろわない"),
        (lambda: repro.external("x", BONES, poses(), (0.0, 0.2, 0.1, 0.3), {}), "負か有限でない"),
        (lambda: repro.external("x", BONES, poses(), (0.0, 0.2, math.inf, math.inf), {}), "負か有限でない"),
        (lambda: repro.external("x", BONES, [], (), {}), "合わない"),
        (lambda: repro.external("x", BONES, [[at(math.nan, 0.0, 0.0)] * 2] * 4, TIMES, {}), "行列でない"),
        (lambda: repro.external("x", BONES, [[at(0.0, 0.0, 0.0)[:2]] * 2] * 4, TIMES, {}), "行列でない"),
        (lambda: repro.external("x", BONES, poses(), TIMES, {}, [[(0.0, 0.0, 0.0)] * 2] * 3), "骨の位置の数"),
        (lambda: repro.external("x", BONES, poses(), TIMES, {}, marks=(Tag.MOVE,)), "の数が違う"),
    ],
)
def test_そろわない外部の記録は拒む(build: Callable[[], Record], why: str) -> None:
    with pytest.raises(Rejected, match=f"{why}.*直し方: "):
        build()


def test_設定がJSONに書けなければ拒む() -> None:
    found = repro.external("x", BONES, poses(), TIMES, {"drag": math.nan})
    with pytest.raises(Rejected, match="設定を JSON に書けない"):
        repro.cut(found, Failure(1, 1, (1,), ""))
    late = replace(BONES[0], parent=1)
    with pytest.raises(Rejected, match="親が、自分より前に無い"):
        repro.cut(repro.external("x", (late, BONES[1]), poses(), TIMES, {}), Failure(1, 1, (1,), ""))


def sample() -> ReproCase:
    return repro.cut(repro.external("x", BONES, poses(), TIMES, {}), Failure(2, 2, (1,), "伸び"), Margins(1, 1))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"schema": "yurecheck.repro/9"}, "版が対応していない"),
        ({"extra": 1}, "項目が決まりと違う"),
        ({"start_tick": 3}, "入れ子になっていない"),
        ({"start_tick": -1}, "入れ子になっていない"),
        ({"end_tick": 4}, "入れ子になっていない"),
        ({"source_ticks": 3}, "入れ子になっていない"),
        ({"start_tick": 0}, "区間の 4 刻みと違う"),
        ({"times_s": [0.3, 0.2, 0.5]}, "前の刻みより戻っている"),
        ({"dt_s": [0.1, -0.1, 0.1]}, "負か有限でない"),
        ({"dt_s": [0.1, "0.1", 0.1]}, "数の行列でない"),
        ({"frame_tags": [0, 9, 0]}, "決まりの無い番号"),
        ({"teleport": [0, 1, 0]}, "真偽でない"),
        ({"observed": [[None]] * 3}, "骨の数が"),
        ({"observed": [[None, [0.0, 0.0]]] * 3}, "3 個の数でない"),
        ({"primary": [[[[1.0]], [[1.0]]]] * 3}, "行列でない"),
        ({"bones": []}, "壊れた骨の番号が無いか"),
        ({"failure": {"first_tick": 2, "last_tick": 2, "bones": [5], "reason": ""}}, "壊れた骨の番号が無いか"),
        ({"failure": {"first_tick": 2, "last_tick": 2, "bones": [], "reason": ""}}, "壊れた骨の番号が無いか"),
        ({"failure": 3}, "表でない"),
        ({"settings": []}, "表でない"),
    ],
)
def test_壊れた再現のJSONは拒む(change: dict[str, Json], why: str) -> None:
    broken = jsonvalue.canonical({**repro.as_json(sample()), **change})
    with pytest.raises(Rejected, match=f"{why}.*直し方: "):
        repro.load(broken)


def test_骨の順と親が壊れていれば拒む() -> None:
    case = sample()
    root, hair = case.bones
    for bones, why in (
        ((hair, root), "親 0 が"),
        ((root, root), "小さい順"),
        ((replace(root, index=-1), hair), "小さい順"),
    ):
        with pytest.raises(Rejected, match=why):
            replace(case, bones=bones)


def test_JSONでない文と読めないファイルは拒む(tmp_path: Path) -> None:
    text = repro.text(sample())
    for broken, why in (
        (text[:-20], "JSON として読めない"),
        ("[]", "表でない"),
        (text.replace("0.41", "NaN", 1), "NaN"),
    ):
        with pytest.raises(Rejected, match=why):
            repro.load(broken)
    with pytest.raises(Rejected, match="再現のファイルを読めない"):
        repro.read(tmp_path / "無い.json")


def test_要る配列の無い軌跡は拒む(tmp_path: Path) -> None:
    trace = traced(tmp_path)
    kept = {name: values for name, values in trace.arrays.items() if name not in ("dt", "frame_tags")}
    with pytest.raises(Rejected, match="配列 dt が無い"):
        repro.traced(replace(trace, arrays=kept), chain.SKELETON.bones)
    plain = {**kept, "dt": trace.arrays["dt"]}
    assert set(repro.traced(replace(trace, arrays=plain), chain.SKELETON.bones).marks) == {Tag.MOVE}
    with pytest.raises(Rejected, match="骨と合わない"):
        repro.traced(trace, chain.SKELETON.bones[:-1])
    with pytest.raises(Rejected, match="の数が違う"):
        repro.traced(replace(trace, ticks=trace.ticks[:-1]), chain.SKELETON.bones)
    flat = {**trace.arrays, "bones/pos": trace.arrays["bones/pos"][:, :-1]}
    with pytest.raises(Rejected, match="骨の位置の形"):
        repro.traced(replace(trace, arrays=flat), chain.SKELETON.bones)


def imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {entry.name for entry in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found |= {node.module, *(f"{node.module}.{entry.name}" for entry in node.names)}
    return {name for name in found if name.split(".")[0] in ("yurecheck", "numpy")}


def test_再現の切り出しは間接にも物差しを読み込まない() -> None:
    seen: set[str] = set()
    waiting = {"yurecheck.report.repro"}
    while waiting:
        name = waiting.pop()
        seen.add(name)
        path = CORE / f"{name.replace('.', '/')}.py"
        if path.is_file():
            waiting |= imported(path) - seen
    assert "yurecheck.trace.store" in seen
    assert not [name for name in seen if name.startswith("yurecheck.ruler")]
    assert "numpy" not in imported(CORE / "yurecheck/report/repro.py")
