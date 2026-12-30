import math
import tarfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.assets import skeleton
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import receiver, thresholds
from yurecheck.synthetic import chain, humanoid, scene
from yurecheck.trace import store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Judgment, Outcome

LINES = thresholds.load()
RULER = (0, 2)
HANGING = (4, 6)


def written(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return store.read(directory)


def with_array(recording: Recording, name: str, values: Values) -> Recording:
    loaded = {**recording.arrays, name: values}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


def with_ticks(recording: Recording, changed: Sequence[tuple[int, dict[str, Json]]]) -> Recording:
    rows = [dict(row) for row in recording.ticks]
    for index, values in changed:
        rows[index].update(values)
    return replace(recording, ticks=rows)


def placed(recording: Recording, frame: int, bone: int, axis: int, value: float) -> Recording:
    points = recording.arrays["bones/pos"].copy()
    points[frame, bone, axis] = value
    return with_array(recording, "bones/pos", points)


def broken(directory: Path) -> Trace:
    trace = written(directory, scene.recording("unity", 3, 60))
    (directory / "dt.npy").unlink()
    found = store.read(directory)
    assert trace.findings == ()
    return found


def test_読み込んだままの骨は素材のファイルの位置にある_変換の誤りを往復で打ち消させない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 60)
    good = receiver.facing(written(tmp_path / "good", recording), chain.SKELETON, LINES)
    assert good.outcome is Outcome.PASS
    assert good.detail.endswith("(線は 0.0001 m)")
    flipped = receiver.facing(written(tmp_path / "flipped", placed(recording, 0, 1, 0, -0.2)), chain.SKELETON, LINES)
    assert flipped == Judgment(
        "P01 向き",
        Outcome.FAIL,
        "読み込んだままの骨 marker_left が、素材のファイルの位置から 0.4 m 離れている(線は 0.0001 m)。"
        "直し方: 受け口の座標の変換の軸と単位を、素材の取り込みの変換と合わせる",
    )
    later = written(tmp_path / "later", placed(recording, 1, 1, 0, -0.2))
    assert receiver.facing(later, chain.SKELETON, LINES).outcome is Outcome.PASS
    fewer = replace(chain.SKELETON, bones=chain.SKELETON.bones[:-1])
    assert receiver.facing(later, fewer, LINES).outcome is Outcome.NOT_OBSERVED


def test_有限でない位置は向きと単位の合格にしない(tmp_path: Path) -> None:
    trace = written(tmp_path, placed(scene.recording("unity", 3, 60), 0, 2, 1, float("nan")))
    assert receiver.facing(trace, chain.SKELETON, LINES).outcome is Outcome.FAIL
    assert receiver.unit(trace, RULER, 0.3, LINES).outcome is Outcome.FAIL


def test_決まった長さの骨はどの刻みでもその長さ_単位の取り違えを見つける(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 60)
    assert receiver.unit(written(tmp_path / "good", recording), RULER, 0.3, LINES).outcome is Outcome.PASS
    longer = receiver.unit(written(tmp_path / "bad", placed(recording, 2, 2, 1, 1.31)), RULER, 0.3, LINES)
    assert longer.outcome is Outcome.FAIL
    assert longer.detail.startswith("長さ 0.3 m の骨の長さが 0.01 m ずれている(線は 0.0001 m)。")


def test_道具に渡した刻みは目録の刻みかその単精度の値を1回だけ(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 30)
    single = receiver.single(1.0 / 30.0)
    assert single != 1.0 / 30.0
    assert abs(single - 1.0 / 30.0) < 2e-9
    changes: list[tuple[list[Json] | None, Outcome]] = [
        ([1.0 / 30.0], Outcome.PASS),
        ([single], Outcome.PASS),
        ([1.0 / 60.0, 1.0 / 60.0], Outcome.FAIL),
        ([1.0 / 60.0], Outcome.FAIL),
        ([], Outcome.FAIL),
        (None, Outcome.NOT_OBSERVED),
    ]
    for index, (steps, outcome) in enumerate(changes):
        reason = "道具が返さない" if steps is None else None
        trace = written(
            tmp_path / str(index), with_ticks(recording, [(2, {"inner_dts": steps, "inner_missing_reason": reason})])
        )
        found = receiver.passed_step(trace)
        assert found.outcome is outcome
        assert outcome is Outcome.PASS or found.detail.startswith("行 2 ")


def test_重力0で動かさない鎖は動かない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 60)
    assert receiver.still(written(tmp_path / "good", recording), LINES) == Judgment(
        "P04 静止", Outcome.PASS, "静止の揺れは最大 0(線は 1e-05)"
    )
    moved = recording.arrays["bones/final"].copy()
    moved[2, 5, 1, 3] += 2e-5
    found = receiver.still(written(tmp_path / "bad", with_array(recording, "bones/final", moved)), LINES)
    assert found.outcome is Outcome.FAIL
    assert "フレーム 2 で骨が 2e-05 動いた" in found.detail


def test_剛性0の鎖は最後に真下を向く_重力の向きと受け渡しを確かめる(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 60)
    down = receiver.hang(written(tmp_path / "down", recording), HANGING, LINES)
    assert down.outcome is Outcome.PASS
    upward = placed(recording, 2, HANGING[1], 1, 1.5)
    found = receiver.hang(written(tmp_path / "up", upward), HANGING, LINES)
    assert found.outcome is Outcome.FAIL
    assert "真下から 180 度ずれている(線は 1 度)" in found.detail
    early = written(tmp_path / "early", placed(recording, 1, HANGING[1], 1, 1.5))
    assert receiver.hang(early, HANGING, LINES).outcome is Outcome.PASS
    assert receiver.hang(early, (4, 4), LINES).outcome is Outcome.NOT_OBSERVED


def test_静止と重力は道具を切った実行には当てない(tmp_path: Path) -> None:
    trace = written(tmp_path, scene.recording("unity", 3, 60, tool_enabled=False))
    assert receiver.still(trace, LINES).outcome is Outcome.NOT_APPLICABLE
    assert receiver.hang(trace, HANGING, LINES).outcome is Outcome.NOT_APPLICABLE


def restarted(fresh: Recording, moved: Recording, first: int) -> Recording:
    loaded = {name: arrays.join([values[:first], fresh.arrays[name][:-first]]) for name, values in moved.arrays.items()}
    return with_ticks(
        replace(moved, arrays=loaded, summary=summary.count(loaded, moved.ticks)), [(first, {"reset": True})]
    )


def test_リセットの後は新しく始めた実行とビット一致する_前の動きを持ち越さない(tmp_path: Path) -> None:
    fresh = scene.recording("unity", 6, 60)
    again = restarted(fresh, fresh, 2)
    first = written(tmp_path / "fresh", fresh)
    assert receiver.reset(written(tmp_path / "good", again), first) == Judgment(
        "P06 リセット", Outcome.PASS, "リセットの後の 4 刻みが、新しい実行とビット一致した"
    )
    kept = again.arrays["bones/rot"].copy()
    kept[3, 5, 0] = 1e-7
    found = receiver.reset(written(tmp_path / "bad", with_array(again, "bones/rot", kept)), first)
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("リセットの後の 4 刻みで、bones/rot が新しい実行と違う。")


def test_リセットの印が1回でないか動きが違えばリセットを判定しない(tmp_path: Path) -> None:
    fresh = scene.recording("unity", 6, 60)
    first = written(tmp_path / "fresh", fresh)
    assert "途中のリセットが 0 回" in receiver.reset(first, first).detail
    other = written(tmp_path / "other", with_ticks(fresh, [(0, {"reset": True}), (2, {"reset": True})]))
    found = receiver.reset(other, first)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert found.detail.startswith("リセットの後の一次姿勢が、新しい実行の一次姿勢と違う。")


def test_計測不成立の実行はどの約束でも合格にしない(tmp_path: Path) -> None:
    trace = broken(tmp_path)
    found = (
        receiver.facing(trace, chain.SKELETON, LINES),
        receiver.unit(trace, RULER, 0.3, LINES),
        receiver.passed_step(trace),
        receiver.still(trace, LINES),
        receiver.hang(trace, HANGING, LINES),
        receiver.reset(trace, trace),
    )
    assert [judgment.outcome for judgment in found] == [Outcome.NOT_OBSERVED] * 6


@pytest.mark.parametrize(
    ("key", "value", "unit"),
    [
        (receiver.P01_LINE, 1e-4, "m"),
        (receiver.P02_LINE, 1e-4, "m"),
        (receiver.P04_LINE, 1e-5, "m"),
        (receiver.P05_LINE, 1.0, "deg"),
    ],
)
def test_受け口の約束の線は仮の状態で台帳にある(key: str, value: float, unit: str) -> None:
    found = LINES.entries[key]
    assert (found.value, found.unit, found.state) == (value, unit, thresholds.State.PROVISIONAL)


def test_骨の道筋は刻みごとの3つの数() -> None:
    points = arrays.of([[[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]], [[7.0, 8.0, 9.0], [0.5, 0.25, 0.0]]], "<f4")
    assert arrays.path(points, 1) == ((4.0, 5.0, 6.0), (0.5, 0.25, 0.0))
    assert arrays.same_bits(arrays.rows(points, 1, 1), points[1:])
    assert not arrays.same_bits(points, points.astype("<f8"))
    assert skeleton.rest_positions(chain.SKELETON)[HANGING[1]][1] == pytest.approx(0.7)


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("unity-third")
    archive = Path(__file__).resolve().parents[2] / "runs" / "unity" / "results.tar.xz"
    with tarfile.open(archive) as packed:
        wanted = [found for found in packed.getmembers() if "/run/results/" in found.name]
        packed.extractall(directory, wanted, filter="data")
    return directory / "unity-third" / "run" / "results"


def reacting(directory: Path, slide: tuple[float, int], turn: tuple[float, int], declared: int) -> Judgment:
    base = scene.recording("unity", 12, 60, teleport_tick=4)
    final = np.tile(np.eye(3, 4), (12, len(chain.PARENTS), 1, 1))
    final[slide[1] :, HANGING[1], 0, 3] = slide[0]
    skew = np.array([[0.0, -1.0, 1.0], [1.0, 0.0, -1.0], [-1.0, 1.0, 0.0]]) / math.sqrt(3.0)
    turned = np.eye(3) + math.sin(turn[0]) * skew + (1.0 - math.cos(turn[0])) * (skew @ skew)
    final[turn[1] :, HANGING[1], :, :3] = turned
    tool = {**jsonvalue.member(base.header, "tool"), "output_delay_ticks": declared}
    changed = with_array(replace(base, header={**base.header, "tool": tool}), "bones/final", final)
    return receiver.reaction(written(directory, changed), HANGING, LINES)


def test_回転だけの反応でも鎖の遅れを測り_同梱のUnityの記録の判定は変わらない(tmp_path: Path, recorded: Path) -> None:
    for index, angle in enumerate((1.5e-5, 1.0)):
        found = reacting(tmp_path / f"good{index}", (0.0, 4), (angle, 5), 1)
        assert found == Judgment(
            "P13 遅れ(揺れの鎖)", Outcome.PASS, "鎖の反応は 1 刻み後に出て、目録の出力の遅れと一致した"
        )
        wrong = reacting(tmp_path / f"wrong{index}", (0.0, 4), (angle, 5), 0)
        assert wrong.outcome is Outcome.FAIL
        assert wrong.detail.startswith("鎖の反応は 1 刻み後に出たが、目録の output_delay_ticks は 0。")
    assert "鎖が動かない" in reacting(tmp_path / "small", (0.0, 4), (0.5e-5, 4), 0).detail
    assert "前から鎖が動いている" in reacting(tmp_path / "early", (0.0, 4), (1.5e-5, 3), 0).detail
    saved = {
        path.name: receiver.reaction(store.read(path), humanoid.CHAIN, LINES) for path in sorted(recorded.iterdir())
    }
    name = "P13 遅れ(揺れの鎖)"
    passed = Judgment(name, Outcome.PASS, "鎖の反応は 0 刻み後に出て、目録の出力の遅れと一致した")
    switched = Judgment(name, Outcome.NOT_APPLICABLE, "道具を切った実行。P13 は道具を入れた実行で判定する")
    unmarked = Judgment(
        name,
        Outcome.NOT_OBSERVED,
        "瞬間移動の刻みが []。直し方: 3 番目以降の刻みの1つだけで、根を瞬間移動する",
    )
    special = {
        "reference-struck": passed,
        "univrm-struck": passed,
        "loaded": switched,
        "off-sway": switched,
    }
    assert len(saved) == 29
    assert saved == {**dict.fromkeys(saved, unmarked), **special}


def test_鎖の並進と回転の反応は同じ刻みのときだけ遅れにし_食い違えば未観測にする(tmp_path: Path) -> None:
    assert reacting(tmp_path / "both", (0.5, 6), (1.0, 6), 2).outcome is Outcome.PASS
    assert reacting(tmp_path / "slide", (0.5, 6), (0.0, 4), 2).outcome is Outcome.PASS
    found = reacting(tmp_path / "parted", (0.5, 6), (1.0, 4), 0)
    assert found.outcome is Outcome.NOT_OBSERVED
    assert "(並進は 2 刻み後、回転は 0 刻み後)" in found.detail
