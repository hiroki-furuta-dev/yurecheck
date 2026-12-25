import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.engine import suite
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import breaking, thresholds
from yurecheck.judge.thresholds import State
from yurecheck.metrics import breaking as metrics
from yurecheck.metrics.breaking import Part
from yurecheck.synthetic import humanoid, player
from yurecheck.trace import manifest, store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Judgment, Outcome

LINES = thresholds.load()
CASES = {entry.name: entry for entry in suite.cases()}
BONES = humanoid.SKELETON
PART = Part("chain", humanoid.CHAIN)
TIP = humanoid.CHAIN[-1]
CORE = manifest.SCHEMAS.parent / "core" / "yurecheck"


def flowed(name: str) -> Recording:
    return player.simulated(CASES[name].job, player.spring_of(CASES[name]))


STILL = flowed("univrm-still")
SWAYED = flowed("univrm-sway-0")


def traced(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return store.read(directory)


def with_array(recording: Recording, name: str, values: Values) -> Recording:
    loaded = {**recording.arrays, name: values}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


def with_value(recording: Recording, name: str, place: tuple[int, ...], value: float) -> Recording:
    values = recording.arrays[name].copy()
    values[place] = value
    return with_array(recording, name, values)


def cell(recording: Recording, place: tuple[int, int, int]) -> float:
    frame, bone, axis = place
    return arrays.path(recording.arrays["bones/pos"], bone)[frame][axis]


def moved(recording: Recording, frame: int, axis: int, amount: float) -> Recording:
    place = (frame, TIP, axis)
    return with_value(recording, "bones/pos", place, cell(recording, place) + amount)


def with_tool(recording: Recording, **changed: Json) -> Recording:
    tool = {**jsonvalue.member(recording.header, "tool"), **changed}
    return replace(recording, header={**recording.header, "tool": tool})


def alone(trace: Trace) -> list[Judgment]:
    return [
        breaking.finite(trace),
        breaking.stretch(trace, BONES, LINES),
        breaking.swing(trace, BONES, PART, LINES),
        breaking.speed(trace, BONES, PART, LINES),
    ]


@pytest.mark.parametrize("kind", ["still", "hang", "sway-0", "stiff", "struck", "reset", "rate-120", "deform"])
def test_正しい揺れは壊れたと数えない_瞬間移動とリセットの跳びも道具のせいにしない(tmp_path: Path, kind: str) -> None:
    found = alone(traced(tmp_path, flowed(f"univrm-{kind}")))
    assert [entry.outcome for entry in found] == [Outcome.PASS] * 4
    assert breaking.layer(found) is Outcome.PASS


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_出力の有限でない値は1つでも破綻_計測不成立の指摘があっても隠さない(tmp_path: Path, value: float) -> None:
    trace = traced(tmp_path, with_value(SWAYED, "bones/pos", (7, BONES.probe[1], 1), value))
    marked = replace(trace, findings=(Finding("coordinates-probe", "bones/pos", "体積が違う"),))
    for each in (trace, marked):
        assert breaking.finite(each) == Judgment(
            "層① 非有限",
            Outcome.FAIL,
            "NaN か無限大がある: bones/pos に 1 個。直し方: その値が出た最初の刻みの、道具の設定と入力を確かめる",
        )
    assert breaking.finite(replace(marked, arrays=SWAYED.arrays)).outcome is Outcome.NOT_OBSERVED


def test_有限でない先端はほかの指標でも合格にしない(tmp_path: Path) -> None:
    found = alone(traced(tmp_path, with_value(SWAYED, "bones/pos", (7, TIP, 1), math.nan)))
    assert [entry.outcome for entry in found] == [Outcome.FAIL] * 4


def test_一次姿勢の有限でない値は未観測_入力の誤りを道具の破綻に数えない(tmp_path: Path) -> None:
    found = alone(traced(tmp_path, with_value(SWAYED, "bones/primary", (3, 0, 0, 3), math.nan)))
    assert [entry.outcome for entry in found] == [Outcome.NOT_OBSERVED] * 4
    assert found[1].detail.startswith("一次姿勢に有限でない値がある。直し方: ")


def test_道具を切った実行は適用外で層の状態も適用外(tmp_path: Path) -> None:
    found = alone(traced(tmp_path, with_tool(SWAYED, enabled=False)))
    assert [entry.outcome for entry in found] == [Outcome.NOT_APPLICABLE] * 4
    assert breaking.layer(found) is Outcome.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("amount", "outcome"), [(-2e-5, Outcome.FAIL), (2e-5, Outcome.FAIL), (-5e-6, Outcome.PASS), (5e-6, Outcome.PASS)]
)
def test_骨の伸びは一次姿勢の長さとの割合で測り_縮みも数える(tmp_path: Path, amount: float, outcome: Outcome) -> None:
    found = breaking.stretch(traced(tmp_path, moved(STILL, 12, 2, amount)), BONES, LINES)
    assert found.outcome is outcome
    assert "倍(線は 0.0001)" in found.detail
    assert ("。フレーム 12 の chain3。直し方: " in found.detail) is (outcome is Outcome.FAIL)


def test_長さの無い骨の伸びは下限の長さで割る_丸めの差を大きな割合にしない() -> None:
    actual = arrays.floats(arrays.of([[1e-6, 2.0]], "<f8"))
    wanted = arrays.floats(arrays.of([[0.0, 2.0]], "<f8"))
    assert arrays.numbers(arrays.stretched(actual, wanted, 1e-3)) == (pytest.approx(1e-3), 0.0)


def flipped(extra: float) -> Recording:
    points = STILL.arrays["bones/pos"].copy()
    root = cell(STILL, (20, humanoid.CHAIN[0], 2))
    for bone in humanoid.CHAIN[1:]:
        points[20:, bone, 2] = 2.0 * root - cell(STILL, (20, bone, 2))
    points[20:, TIP, 2] = 2.0 * root - cell(STILL, (20, TIP, 2)) + extra
    return with_array(STILL, "bones/pos", points)


def test_裏返った鎖は長さの2倍まで動く_長さを保つ動きを発散に数えない(tmp_path: Path) -> None:
    whole = breaking.swing(traced(tmp_path / "whole", flipped(0.0)), BONES, PART, LINES)
    assert whole == Judgment(
        "層① 発散の変位(chain)", Outcome.PASS, "揺れの大きさは最大で部位の長さの 2 倍、600 mm(線は 2.01 倍)"
    )
    beyond = breaking.swing(traced(tmp_path / "beyond", flipped(0.01)), BONES, PART, LINES)
    assert beyond.outcome is Outcome.FAIL
    assert "2.03 倍、610 mm(線は 2.01 倍)。フレーム 20 の chain3。直し方: " in beyond.detail


def test_1本だけの部位は長さが無いので未観測(tmp_path: Path) -> None:
    found = breaking.swing(traced(tmp_path, STILL), BONES, Part("tip", (TIP,)), LINES)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert found.detail.startswith("部位の長さが 0。直し方: ")


def test_部位の長さは最初の刻みの一次姿勢で測る_後の演出の伸びで揺れの割合を変えない(tmp_path: Path) -> None:
    longer = with_value(STILL, "bones/primary", (1, TIP, 2, 3), -0.5)
    assert metrics.reach(traced(tmp_path, longer), BONES, PART) == pytest.approx(0.3)


def test_計測不成立の実行はどの指標でも合否にしない(tmp_path: Path) -> None:
    trace = replace(traced(tmp_path, SWAYED), findings=(Finding("array-sha256", "dt", "違う"),))
    assert [entry.outcome for entry in alone(trace)] == [Outcome.NOT_OBSERVED] * 4
    assert breaking.carried(trace, trace, LINES).outcome is Outcome.NOT_OBSERVED


def test_1刻みの跳びは身長で割った速さで見つける_線の下の速さは通す(tmp_path: Path) -> None:
    fast = breaking.speed(traced(tmp_path / "fast", moved(STILL, 10, 1, 0.68)), BONES, PART, LINES)
    assert fast.outcome is Outcome.FAIL
    assert "身長の 25.5 倍、40.8 m/s(線は 25 倍)。フレーム 10 の chain3。直し方: " in fast.detail
    slow = breaking.speed(traced(tmp_path / "slow", moved(STILL, 10, 1, 0.66)), BONES, PART, LINES)
    assert slow.outcome is Outcome.PASS


@pytest.mark.parametrize("event", ["reset", "teleport"])
def test_リセットと瞬間移動の刻みだけを速さから外す_次の刻みの跳びは見逃さない(tmp_path: Path, event: str) -> None:
    jumped = moved(STILL, 10, 1, 0.68)

    def marked(frames: tuple[int, ...]) -> Trace:
        rows = [{**row, event: True} if index in frames else row for index, row in enumerate(jumped.ticks)]
        changed = replace(jumped, ticks=rows, summary=summary.count(jumped.arrays, rows))
        return traced(tmp_path / str(len(frames)), changed)

    once = breaking.speed(marked((10,)), BONES, PART, LINES)
    assert once.outcome is Outcome.FAIL
    assert "フレーム 11 の chain3" in once.detail
    assert breaking.speed(marked((10, 11)), BONES, PART, LINES).outcome is Outcome.PASS


def test_身長の無い目録では速さを未観測にする(tmp_path: Path) -> None:
    trace = traced(tmp_path, STILL)
    asset = jsonvalue.member(trace.manifest.raw, "asset")
    heights: tuple[Json, ...] = (None, 0.0, True)
    for height in heights:
        raw = {**trace.manifest.raw, "asset": {**asset, "height_m": height}}
        found = breaking.speed(replace(trace, manifest=replace(trace.manifest, raw=raw)), BONES, PART, LINES)
        assert found.outcome is Outcome.NOT_OBSERVED
        assert found.detail.startswith("目録に身長が無い。直し方: ")


def test_揺れの成分は部位の固定端の向きで見る_体の回転と移動を揺れに数えない(tmp_path: Path) -> None:
    trace = traced(tmp_path, SWAYED)
    rigid = arrays.numbers(metrics.followed(trace, BONES))
    fixed = BONES.bones[humanoid.CHAIN[0]].parent
    points = trace.arrays["bones/pos"].copy()
    for frame in range(trace.manifest.frames):
        for axis in range(3):
            row = (frame * len(BONES.bones) + fixed) * 12 + axis * 4
            home = (frame * len(BONES.bones) + TIP) * 12 + axis * 4 + 3
            points[frame, TIP, axis] = rigid[home] + 0.03 * rigid[row + 1] + 0.04 * rigid[row + 2]
    shifted = replace(trace, arrays={**trace.arrays, "bones/pos": points})
    seen = arrays.columns(metrics.swing(shifted, BONES, PART), (3,))
    wanted = arrays.of([[[0.0, 0.03, 0.04]]] * trace.manifest.frames, "<f8")
    assert max(arrays.apart(seen, wanted)) < 1e-6
    assert metrics.farthest(shifted, BONES, Part("tip", (TIP,))).value == pytest.approx(0.05, abs=1e-6)


def test_決定的と申告した道具の反復は最後のビットまで同じ(tmp_path: Path) -> None:
    same = [traced(tmp_path / str(index), SWAYED) for index in range(3)]
    assert breaking.repeated(same, LINES) == Judgment(
        "層① 反復の不一致",
        Outcome.PASS,
        "3 本の差は、位置の 99 % 点 0 m、最大 0 m、向きの最大 0 度(ビット一致)",
    )
    height = cell(SWAYED, (-1, TIP, 1))
    nudged = with_value(SWAYED, "bones/pos", (-1, TIP, 1), height * (1.0 + 2.0**-23))
    other = traced(tmp_path / "other", nudged)
    changed = breaking.repeated([*same[:2], other], LINES)
    assert changed.outcome is Outcome.FAIL
    assert "決定的と申告した道具なのに、ビットが一致しない。直し方: " in changed.detail
    carried = breaking.carried(same[0], other, LINES)
    assert (carried.name, carried.outcome) == ("層① 状態の持ち越し", Outcome.FAIL)
    assert breaking.repeated(same[:2], LINES).outcome is Outcome.NOT_OBSERVED


def shifted(amount: float) -> Recording:
    points = arrays.floats(SWAYED.arrays["bones/pos"])
    points[..., 1] += amount
    return with_array(SWAYED, "bones/pos", points.astype(np.float32))


def turned(degrees: float) -> Recording:
    half = math.radians(degrees) / 2.0
    first = with_value(SWAYED, "bones/rot", (0, 0, 0), math.sin(half))
    return with_value(first, "bones/rot", (0, 0, 3), math.cos(half))


@pytest.mark.parametrize(
    ("recording", "outcome"),
    [
        (shifted(4e-4), Outcome.PASS),
        (shifted(6e-4), Outcome.FAIL),
        (moved(SWAYED, 4, 1, 1.9e-3), Outcome.PASS),
        (moved(SWAYED, 4, 1, 2.1e-3), Outcome.FAIL),
        (turned(0.19), Outcome.PASS),
        (turned(0.21), Outcome.FAIL),
    ],
    ids=["全体が線の中", "全体が線の外", "1点が線の中", "1点が線の外", "向きが線の中", "向きが線の外"],
)
def test_幅つきの道具の反復は位置の99パーセント点と最大と向きの線で判定する(
    tmp_path: Path, recording: Recording, outcome: Outcome
) -> None:
    plain = traced(tmp_path / "plain", with_tool(SWAYED, determinism="tolerance"))
    other = traced(tmp_path / "other", with_tool(recording, determinism="tolerance"))
    found = breaking.carried(plain, other, LINES)
    assert found.outcome is outcome
    assert "(線は 0.0005 m、0.002 m、0.2 度)" in found.detail


def test_違う入力の実行を反復に混ぜない(tmp_path: Path) -> None:
    trace = traced(tmp_path, SWAYED)
    for changed in (replace(trace.manifest, run_id="0" * 64), replace(trace.manifest, frames=59)):
        found = breaking.carried(trace, replace(trace, manifest=changed), LINES)
        assert found.outcome is Outcome.NOT_OBSERVED
        assert found.detail.startswith("run_id か刻みの数の違う実行が混ざっている。直し方: ")


def test_層の状態は不合格を先に_次に未観測を出す_合格の数で薄めない() -> None:
    def of(*outcomes: Outcome) -> list[Judgment]:
        return [Judgment("x", outcome, "") for outcome in outcomes]

    assert breaking.layer(of(Outcome.PASS, Outcome.NOT_OBSERVED, Outcome.FAIL)) is Outcome.FAIL
    assert breaking.layer(of(Outcome.PASS, Outcome.NOT_OBSERVED)) is Outcome.NOT_OBSERVED
    assert breaking.layer(of(Outcome.NOT_APPLICABLE, Outcome.PASS)) is Outcome.PASS
    assert breaking.layer([]) is Outcome.NOT_APPLICABLE


def test_指標と層の判定は物差しを読み込まない_揺れの正はエンジンの実装だから() -> None:
    sources = [*sorted((CORE / "metrics").glob("*.py")), CORE / "judge" / "breaking.py"]
    assert len(sources) >= 3
    assert [path.name for path in sources if "yurecheck.ruler" in path.read_text(encoding="utf-8")] == []


def test_層の線は仮の状態で台帳にある_人の評価と実測で決め直せる() -> None:
    wanted = {
        breaking.STRETCH_LINE: 1e-4,
        breaking.FLOOR: 1e-3,
        breaking.SWING_LINE: 2.01,
        breaking.SPEED_LINE: 25.0,
        breaking.HIGH_LINE: 5e-4,
        breaking.MOST_LINE: 2e-3,
        breaking.TURN_LINE: 0.2,
    }
    assert {key: LINES.value(key) for key in wanted} == wanted
    assert {LINES.entries[key].state for key in wanted} == {State.PROVISIONAL}
