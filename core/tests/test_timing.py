from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.ext import arrays
from yurecheck.judge import thresholds
from yurecheck.synthetic import chain, scene
from yurecheck.trace import inspect, store, timing
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Status


def examined(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def with_dt(recording: Recording, values: list[float]) -> Recording:
    ticks = [{**row, "outer_dt": value} for row, value in zip(recording.ticks, values, strict=True)]
    return replace(recording, arrays={**recording.arrays, "dt": arrays.of(values, "<f8")}, ticks=ticks)


@pytest.mark.parametrize("fps", [30, 60, 90, 120])
def test_固定の刻みでは各フレームのdtが1_fpsと一致する_刻みのずれた軌跡で時間の指標を出さない(
    tmp_path: Path, fps: int
) -> None:
    good = examined(tmp_path / "good", scene.recording("unity", 5, fps))
    assert good.status is Status.ESTABLISHED
    step = 1.0 / fps
    bad = examined(
        tmp_path / "bad", with_dt(scene.recording("unity", 5, fps), [step, step, step + 1e-6, step, step * 2])
    )
    assert bad.status is Status.NOT_ESTABLISHED
    assert bad.findings == (
        Finding(
            "dt-mismatch",
            "dt",
            f"2 フレームの dt が 1/{fps} 秒から 1e-09 秒より離れている(最初はフレーム 2 の {step + 1e-6!r} 秒)",
        ),
    )


def test_dtの線の内側のずれは指摘しない_線は台帳の値を使う() -> None:
    step = 1.0 / 60.0
    assert timing.mismatches([step, step + 5e-10, step - 5e-10], step, 1e-9) == []
    assert timing.mismatches([step + 2e-9, step, step - 2e-9], step, 1e-9) == [0, 2]
    assert timing.mismatches([0.5, 0.75, 1.0], 0.5, 0.25) == [2]
    assert timing.step_findings([0.5, 0.75], 1, 2, 0.25) == []
    assert timing.step_findings([0.25, 0.5], 2, 4, 0.125) == [
        Finding(
            "dt-mismatch", "dt", "1 フレームの dt が 2/4 秒から 0.125 秒より離れている(最初はフレーム 0 の 0.25 秒)"
        )
    ]


def test_dtがNaNや負なら計測不成立_読めない時間を刻みとして数えない() -> None:
    step = 1.0 / 60.0
    assert timing.mismatches([step, float("nan"), -step, float("inf")], step, 1e-9) == [1, 2, 3]


def test_刻みの台帳のdtが配列と違えば計測不成立_2つの記録の食い違いを残さない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    ticks = [dict(row) for row in recording.ticks]
    ticks[2]["outer_dt"] = 1.0 / 30.0
    ticks[3]["outer_dt"] = 1.0 / 30.0
    found = examined(tmp_path, replace(recording, ticks=ticks))
    assert found.findings == (
        Finding("tick-dt", "tick.jsonl:3", "2 行の outer_dt が dt の配列と違う(最初はフレーム 2)"),
    )
    assert timing.ledger_findings([0.5, 0.25], [{"outer_dt": 0.5}, {"outer_dt": 0.25}]) == []
    assert timing.ledger_findings([0.5], [{"outer_dt": 0.25}])[0].where == "tick.jsonl:1"


def test_dtの配列を読めなかった軌跡は刻みの指摘を重ねない_元の指摘だけを残す(tmp_path: Path) -> None:
    store.write(tmp_path, scene.recording("unity", 4, 60))
    (tmp_path / "dt.npy").unlink()
    found = inspect.examine(store.read(tmp_path), thresholds.load(), chain.SKELETON)
    assert [finding.code for finding in found.findings] == ["array-missing"]


def test_配列の値は倍精度の数の並びとして取り出せる() -> None:
    assert arrays.numbers(np.array([[0.5, 1.5], [2.0, -4.0]], dtype=np.float32)) == (0.5, 1.5, 2.0, -4.0)
    assert arrays.numbers(np.array([1, 2], dtype=np.uint8)) == (1.0, 2.0)
