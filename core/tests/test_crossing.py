import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import crossing, thresholds
from yurecheck.synthetic import chain, header, scene
from yurecheck.trace import inspect, store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Judgment, Outcome

FRAMES = 8
FPS = 60


def examined(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def with_array(recording: Recording, name: str, values: Values) -> Recording:
    loaded = {**recording.arrays, name: values}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


def with_part(recording: Recording, part: str, **changed: Json) -> Recording:
    found = {**jsonvalue.member(recording.header, part), **changed}
    return replace(recording, header={**recording.header, part: found})


def pair(directory: Path, other: Recording) -> tuple[Trace, Trace]:
    return (
        examined(directory / "unity", scene.recording("unity", FRAMES, FPS)),
        examined(directory / "unreal", other),
    )


def shifted_primary(amount: float) -> Recording:
    recording = scene.recording("unreal", FRAMES, FPS)
    values = recording.arrays["bones/primary"].copy()
    values[2, 5, 1, 3] -= amount
    return with_array(recording, "bones/primary", values)


def turned_primary(degrees: float) -> Recording:
    recording = scene.recording("unreal", FRAMES, FPS)
    angle = math.radians(degrees)
    values = recording.arrays["bones/primary"].copy()
    values[6, 4, 0:2, 0:2] = [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
    return with_array(recording, "bones/primary", values)


def test_一次姿勢の列Pを両側に流した入力の差は受け入れの線の中_入力が違えば出力の差を道具の差と読めない(
    tmp_path: Path,
) -> None:
    first, second = pair(tmp_path, scene.recording("unreal", FRAMES, FPS))
    assert first.manifest.engine_name == "unity"
    assert second.manifest.engine_name == "unreal"
    assert crossing.input_agreement(first, second, thresholds.load()) == Judgment(
        "E0 入力の一致", Outcome.PASS, "両側の一次姿勢の差は、位置も向きも線の中"
    )


@pytest.mark.parametrize(
    ("other", "outcome"),
    [
        (shifted_primary(5e-5), Outcome.PASS),
        (shifted_primary(2e-4), Outcome.FAIL),
        (turned_primary(0.03), Outcome.PASS),
        (turned_primary(0.1), Outcome.FAIL),
    ],
)
def test_入力の一致は位置0点1mmと向き0点05度の線で分ける_線は台帳の値を使う(
    tmp_path: Path, other: Recording, outcome: Outcome
) -> None:
    first, second = pair(tmp_path, other)
    assert crossing.input_agreement(first, second, thresholds.load()).outcome is outcome
    assert crossing.input_agreement(second, first, thresholds.load()).outcome is outcome


def test_入力の差が線を超えたら位置と向きを分けてフレームつきで出す(tmp_path: Path) -> None:
    moved = shifted_primary(2e-4)
    values = moved.arrays["bones/primary"].copy()
    angle = math.radians(0.1)
    values[6, 4, 0:2, 0:2] = [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
    first, second = pair(tmp_path, with_array(moved, "bones/primary", values))
    assert crossing.input_agreement(first, second, thresholds.load()) == Judgment(
        "E0 入力の一致",
        Outcome.FAIL,
        "フレーム 2 で位置の差が 0.0002 m(線は 0.0001 m)、フレーム 6 で向きの差が 0.1 deg(線は 0.05 deg)。"
        "直し方: 一次姿勢の列の読み込み(座標の変換、骨の対応、補間)を受け口で直す",
    )


def test_モードPでない対にはE0を当てない_リターゲットの差を計算の差と混ぜない(tmp_path: Path) -> None:
    first, second = pair(tmp_path, with_part(scene.recording("unreal", FRAMES, FPS), "motion", mode="R"))
    expected = Judgment(
        "E0 入力の一致", Outcome.NOT_APPLICABLE, "モード P でない実行がある。E0 は一次姿勢の列 P を流した対で判定する"
    )
    assert crossing.input_agreement(first, second, thresholds.load()) == expected
    assert crossing.input_agreement(second, first, thresholds.load()) == expected


Judge = Callable[[Trace, Trace, thresholds.Thresholds], Judgment]


@pytest.mark.parametrize("judge", [crossing.input_agreement, crossing.reference_agreement])
@pytest.mark.parametrize(
    ("other", "reason"),
    [
        (
            with_part(scene.recording("unreal", FRAMES, FPS), "asset", sha256=header.digest("other")),
            "素材の SHA-256 が違う",
        ),
        (scene.recording("unreal", FRAMES + 1, FPS), "フレーム数か刻みの幅が違う"),
        (scene.recording("unreal", FRAMES, FPS * 2), "フレーム数か刻みの幅が違う"),
    ],
)
def test_素材か刻みの違う対は比べない_違う入力の差を両エンジンの差と読まない(
    tmp_path: Path, judge: Judge, other: Recording, reason: str
) -> None:
    first, second = pair(tmp_path, other)
    found = judge(first, replace(second, findings=()), thresholds.load())
    assert found.outcome is Outcome.NOT_OBSERVED
    assert found.detail == f"{reason}。直し方: 同じ素材・同じ刻みの対を渡す"


@pytest.mark.parametrize("judge", [crossing.input_agreement, crossing.reference_agreement])
def test_計測不成立の実行のある対は合否にしない(tmp_path: Path, judge: Judge) -> None:
    first, second = pair(tmp_path, scene.recording("unreal", FRAMES, FPS))
    broken = replace(second, findings=(Finding("dt-mismatch", "dt", "違う"),))
    found = judge(first, broken, thresholds.load())
    assert found.outcome is Outcome.NOT_OBSERVED
    assert found.detail == (
        f"実行 {second.manifest.run_id[:12]} が計測不成立(dt-mismatch)。直し方: 指摘を解消した実行で判定する"
    )


def test_同じ参照のDLLの出力は両側で線の中に入る(tmp_path: Path) -> None:
    first, second = pair(tmp_path, scene.recording("unreal", FRAMES, FPS))
    assert first.manifest.reference_library_sha256 == header.digest("synthetic-reference-library")
    assert crossing.reference_agreement(first, second, thresholds.load()) == Judgment(
        "E1 参照の一致", Outcome.PASS, "同じ参照の DLL の出力は、両側で位置も向きも線の中"
    )


@pytest.mark.parametrize("library", [header.digest("another-build"), None])
def test_両側の目録の参照DLLのhashが違えばE1を判定しない_同じバイナリなら差は観測の経路だけに残る(
    tmp_path: Path, library: str | None
) -> None:
    other = with_part(scene.recording("unreal", FRAMES, FPS), "tool", reference_library_sha256=library)
    first, second = pair(tmp_path, other)
    same = header.digest("synthetic-reference-library")
    assert crossing.reference_agreement(first, second, thresholds.load()) == Judgment(
        "E1 参照の一致",
        Outcome.NOT_OBSERVED,
        f"E1 を判定しない: 両側の参照の DLL の SHA-256 が同じでない({same} と {library})。"
        "直し方: 同じ DLL を両側に置いて取り直す",
    )
    assert crossing.reference_agreement(second, first, thresholds.load()).outcome is Outcome.NOT_OBSERVED
    assert crossing.reference_agreement(second, second, thresholds.load()).outcome is (
        Outcome.NOT_OBSERVED if library is None else Outcome.PASS
    )


def in_centimeters(positions: Values) -> Values:
    return positions.astype(np.float32) * np.float32(100.0)


def mirrored(positions: Values) -> Values:
    return positions.astype(np.float32) * np.array([-1.0, 1.0, 1.0], dtype=np.float32)


def one_tick_late(positions: Values) -> Values:
    return np.concatenate([positions[0:1], positions[:-1]], axis=0)


@pytest.mark.parametrize("control", [in_centimeters, mirrored, one_tick_late])
def test_片側だけの単位と左右と1刻みのずれは参照の一致で落ちる_一致の試験が違いを見つけられることを先に確かめる(
    tmp_path: Path, control: Callable[[Values], Values]
) -> None:
    recording = scene.recording("unreal", FRAMES, FPS)
    first, second = pair(tmp_path, with_array(recording, "bones/pos", control(recording.arrays["bones/pos"])))
    found = crossing.reference_agreement(first, replace(second, findings=()), thresholds.load())
    assert found.outcome is Outcome.FAIL
    assert found.detail.startswith("フレーム ")
    assert "で位置の差が " in found.detail
    assert found.detail.endswith(
        " m(線は 0.0001 m)。直し方: 片側の単位・左右・刻みの対応を、負の対照(片側だけをずらした実行)と比べて切り分ける"
    )


def rolled(degrees: float, sign: float) -> Recording:
    recording = scene.recording("unreal", FRAMES, FPS)
    half = math.radians(degrees) / 2.0
    values = recording.arrays["bones/rot"].copy()
    values[5:6, 3:4] = [0.0, sign * math.sin(half), 0.0, sign * math.cos(half)]
    return with_array(recording, "bones/rot", values)


@pytest.mark.parametrize(
    ("other", "outcome"),
    [
        (rolled(0.03, 1.0), Outcome.PASS),
        (rolled(0.03, -1.0), Outcome.PASS),
        (rolled(0.0, -1.0), Outcome.PASS),
        (rolled(0.2, 1.0), Outcome.FAIL),
        (rolled(0.2, -1.0), Outcome.FAIL),
    ],
)
def test_参照の一致は向きも0点05度の線で分ける_符号だけ違う四元数は同じ向きと数える(
    tmp_path: Path, other: Recording, outcome: Outcome
) -> None:
    first, second = pair(tmp_path, other)
    found = crossing.reference_agreement(first, second, thresholds.load())
    assert found.outcome is outcome
    assert ("フレーム 5 で向きの差が 0.2 deg(線は 0.05 deg)" in found.detail) is (outcome is Outcome.FAIL)
