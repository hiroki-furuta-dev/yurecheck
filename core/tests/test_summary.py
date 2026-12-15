from dataclasses import replace
from pathlib import Path

import numpy as np
from yurecheck.ext import arrays, jsonvalue
from yurecheck.judge import thresholds
from yurecheck.synthetic import chain, scene
from yurecheck.trace import inspect, store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Status


def examined(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def test_受け口の要約が数え直しと違えば計測不成立_受け口の申告を検算なしで使わない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    assert examined(tmp_path / "good", recording).status is Status.ESTABLISHED
    claimed = {**recording.summary, "frames": 5, "nonfinite": 2}
    bad = examined(tmp_path / "bad", replace(recording, summary=claimed))
    assert bad.status is Status.NOT_ESTABLISHED
    assert bad.findings == (
        Finding(
            "summary-mismatch",
            "engine_summary.json",
            "受け口の要約が数え直しと違う: frames(要約 5、数え直し 4)、nonfinite(要約 2、数え直し 0)",
        ),
    )


def test_数え直しはフレームと骨と刻みの範囲と読めない値と位置の範囲を数える() -> None:
    positions = np.array(
        [
            [[0.5, 1.0, -2.0], [0.25, np.nan, 0.0]],
            [[-1.5, 3.0, 0.5], [np.inf, 0.0, 0.0]],
            [[0.0, -4.0, 8.0], [1.0, 1.0, 1.0]],
        ],
        dtype=np.float32,
    )
    loaded = {
        "dt": np.array([0.5, np.nan, 0.5]),
        "bones/pos": positions,
        "frame_tags": np.array([0, 255, 0], dtype=np.uint8),
        "bones/rot": np.array([[[0.0, 0.0, 0.0, np.inf]] * 2] * 3, dtype=np.float32),
    }
    ticks = [{"tick": 7}, {"tick": 8}, {"tick": 9}]
    assert summary.count(loaded, ticks) == {
        "frames": 3,
        "bones": 2,
        "first_tick": 7,
        "last_tick": 9,
        "nonfinite": 9,
        "position_min": [-1.5, -4.0, -2.0],
        "position_max": [1.0, 3.0, 8.0],
    }


def test_位置が全部読めない軌跡は範囲を無しと数える_読めない値から範囲を作らない() -> None:
    loaded = {"dt": np.array([0.5]), "bones/pos": np.full((1, 2, 3), np.nan, dtype=np.float32)}
    found = summary.count(loaded, [{"tick": 0}])
    assert found["position_min"] is None
    assert found["position_max"] is None
    assert found["nonfinite"] == 6
    assert arrays.bounds(np.array([[0.0, np.nan, 0.0]])) is None
    assert arrays.bounds(np.array([[1.0, 2.0, 3.0], [np.nan, 9.0, 9.0], [-1.0, 5.0, 0.5]])) == (
        [-1.0, 2.0, 0.5],
        [1.0, 5.0, 3.0],
    )
    assert arrays.nonfinite(np.array([1.0, np.nan, -np.inf, 0.0], dtype=np.float32)) == 2
    assert arrays.nonfinite(np.array([1, 2], dtype=np.uint8)) == 0


def test_読めない値は数の型の配列だけで数える_印の配列を数に入れない() -> None:
    assert summary.is_float("bones/final")
    assert summary.is_float("mesh/render/skirt")
    assert not summary.is_float("frame_tags")
    assert not summary.is_float("validity/bones")
    assert not summary.is_float("bones/world")


def test_位置の範囲の違いは値を添えて出す(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    claimed = {**recording.summary, "position_max": [9.0, 1.0, 0.0], "last_tick": 4}
    found = examined(tmp_path, replace(recording, summary=claimed)).findings
    assert [finding.code for finding in found] == ["summary-mismatch"]
    wanted = jsonvalue.canonical(recording.summary["position_max"]).strip()
    assert found[0].detail == (
        f"受け口の要約が数え直しと違う: last_tick(要約 4、数え直し 3)、position_max(要約 [9.0,1.0,0.0]、数え直し {wanted})"
    )


def test_形の違う要約は計測不成立_欠けた欄を0として扱わない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    missing = {key: value for key, value in recording.summary.items() if key != "nonfinite"}
    found = examined(tmp_path / "missing", replace(recording, summary=missing)).findings
    assert found == (Finding("summary-malformed", "engine_summary.json", "$: 'nonfinite' is a required property"),)
    extra = examined(tmp_path / "extra", replace(recording, summary={**recording.summary, "passed": True})).findings
    assert [finding.code for finding in extra] == ["summary-malformed"]
    assert "'passed' was unexpected" in extra[0].detail
    loaded = recording.arrays
    assert summary.findings("{", loaded, recording.ticks)[0].code == "summary-malformed"
    assert summary.findings("{", loaded, recording.ticks)[0].detail.startswith("JSON として読めない")
    assert summary.findings("[]", loaded, recording.ticks)[0].code == "summary-malformed"
    assert summary.findings(jsonvalue.canonical(recording.summary), loaded, recording.ticks) == []


def test_要約のファイルを読めなければ計測不成立(tmp_path: Path) -> None:
    store.write(tmp_path, scene.recording("unity", 4, 60))
    (tmp_path / "engine_summary.json").unlink()
    found = inspect.examine(store.read(tmp_path), thresholds.load(), chain.SKELETON).findings
    assert found == (
        Finding("file-missing", "engine_summary.json", "ファイルを読めない: engine_summary.json"),
        Finding("summary-malformed", "engine_summary.json", "要約のファイルを読めない"),
    )
    (tmp_path / "engine_summary.json").write_bytes(b"\xff")
    assert [
        finding.code for finding in inspect.examine(store.read(tmp_path), thresholds.load(), chain.SKELETON).findings
    ] == [
        "file-sha256",
        "summary-malformed",
    ]


def test_配列か刻みを読めなかった軌跡は要約の指摘を重ねない_元の指摘だけを残す() -> None:
    recording = scene.recording("unity", 4, 60)
    text = jsonvalue.canonical({**recording.summary, "frames": 9})
    assert [finding.code for finding in summary.findings(text, recording.arrays, recording.ticks)] == [
        "summary-mismatch"
    ]
    assert summary.findings(text, recording.arrays, []) == []
    for name in ("dt", "bones/pos"):
        partial = {key: value for key, value in recording.arrays.items() if key != name}
        assert summary.findings(text, partial, recording.ticks) == []
