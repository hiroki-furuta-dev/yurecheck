from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge import thresholds
from yurecheck.synthetic import chain, scene
from yurecheck.trace import inspect, orientation, store, summary
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Finding, Status

FRAMES = 4


def examined(directory: Path, name: str, values: Values) -> Trace:
    recording = scene.recording("unity", FRAMES, 60)
    changed = replace(recording, arrays={**recording.arrays, name: values})
    store.write(directory, changed)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


@pytest.mark.parametrize(
    ("name", "shape"),
    [("bones/pos", (FRAMES,)), ("bones/pos", (FRAMES, 21)), ("bones/pos", (FRAMES, 7, 2)), ("bones/rot", (FRAMES,))],
)
def test_次元の合わない配列は例外でなく計測不成立_壊れた形の値を後の計算に渡さない(
    tmp_path: Path, name: str, shape: tuple[int, ...]
) -> None:
    trace = examined(tmp_path, name, np.zeros(shape, dtype=np.float32))
    assert trace.status is Status.NOT_ESTABLISHED
    assert "array-layout" in [finding.code for finding in trace.findings]
    assert name not in trace.arrays
    assert "dt" in trace.arrays


def turned(change: Callable[[Values], None]) -> Values:
    values = scene.recording("unity", FRAMES, 60).arrays["bones/rot"].copy()
    change(values)
    return values


def test_長さが1でない向きは計測不成立_書かれていない向きを0度の差と読まない(tmp_path: Path) -> None:
    def forgotten(values: Values) -> None:
        values[2, 3] = 0.0

    trace = examined(tmp_path / "zero", "bones/rot", turned(forgotten))
    assert trace.findings == (
        Finding(
            "rotation-length",
            "bones/rot",
            "1 フレームで、骨の向きの四元数の長さが 1 から 0.001 より離れている(最初はフレーム 2)。"
            "長さ 0 は、受け口が向きを書いていないことを示す",
        ),
    )
    assert examined(tmp_path / "good", "bones/rot", turned(lambda _: None)).status is Status.ESTABLISHED


def test_向きの長さは線を超えたフレームだけを数え_有限でない値は要約の数え上げに任せる() -> None:
    rotations = arrays.of(
        [
            [[0.0, 0.0, 0.0, 1.0], [0.6, 0.0, 0.0, 0.8]],
            [[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, 0.0, 1.01]],
            [[0.0, 0.0, 0.0, 0.98], [0.0, 0.0, 0.0, 1.0]],
            [[0.0, 0.0, 0.0, float("nan")], [float("inf"), 0.0, 0.0, 1.0]],
        ],
        "<f4",
    )
    assert arrays.off_unit(rotations, 0.001) == (1, 2)
    assert arrays.off_unit(rotations, 0.015) == (2,)
    assert orientation.rotation_findings(rotations, 0.05) == []
    ticks = [{"tick": index} for index in range(FRAMES)]
    loaded = {"dt": np.zeros(FRAMES), "bones/pos": np.zeros((FRAMES, 2, 3), dtype=np.float32), "bones/rot": rotations}
    assert summary.count(loaded, ticks)["nonfinite"] == 2


def test_向きの長さの線は仮の状態で台帳にある() -> None:
    entry = thresholds.load().entries[inspect.ROTATION_LINE]
    assert (entry.value, entry.unit, entry.state) == (0.001, "ratio", thresholds.State.PROVISIONAL)
