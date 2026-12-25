import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import suite, swaying
from yurecheck.engine.job import Tick, Tool
from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import State
from yurecheck.metrics import swaying as metrics
from yurecheck.metrics.breaking import Part
from yurecheck.synthetic import humanoid, player
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

LINES = thresholds.load()
PART = Part("chain", humanoid.CHAIN)
TIP = humanoid.CHAIN[-1]
SECONDS = 4.0
CUT = 6.0
SPAN = 0.5
CASES = {entry.name: entry for entry in suite.cases()}


def waved(directory: Path, fps: int, wave: Callable[[float], float], events: dict[int, str] | None = None) -> Trace:
    frames = int(SECONDS * fps)
    ticks = [Tick(suite.standing())] * frames
    entry = suite.case("still", Tool.UNIVRM, suite.STILL, ticks, fps)
    plain = player.simulated(entry.job, suite.STILL)
    points = arrays.floats(plain.arrays["bones/pos"])
    for frame in range(frames):
        points[frame, TIP, 0] += wave(frame / fps)
    rows: list[dict[str, Json]] = [dict(row) for row in plain.ticks]
    for frame, event in (events or {}).items():
        rows[frame][event] = True
    loaded = {**plain.arrays, "bones/pos": arrays.view(arrays.block(points, "<f4"))}
    store.write(directory, replace(plain, arrays=loaded, ticks=rows, summary=summary.count(loaded, rows)))
    return store.read(directory)


def slow(time: float) -> float:
    return 0.1 * math.sin(2.0 * math.pi * time)


def fine(time: float) -> float:
    return 0.004 * math.sin(2.0 * math.pi * 12.0 * time + 0.4)


@pytest.mark.parametrize("fps", [30, 60, 90, 120])
def test_ばたつきは細かい波の大きさだけを測る_大きくゆっくりした揺れとfpsで値を変えない(
    tmp_path: Path, fps: int
) -> None:
    both = metrics.sway(
        waved(tmp_path / "both", fps, lambda time: slow(time) + fine(time)), humanoid.SKELETON, PART, CUT, SPAN
    )
    assert both.flutter_m == pytest.approx(0.004 / math.sqrt(2.0), rel=0.005)
    assert both.swing_m == pytest.approx(0.1 / math.sqrt(2.0), rel=0.005)
    assert both.length_m == pytest.approx(0.3)
    calm = metrics.sway(waved(tmp_path / "calm", fps, slow), humanoid.SKELETON, PART, CUT, SPAN)
    assert calm.flutter_m is not None
    assert calm.flutter_m < 1e-5


def test_毎刻み裏返る揺れもばたつきに数える_層1の速さの線の下でも見逃さない(tmp_path: Path) -> None:
    found = metrics.sway(
        waved(tmp_path, 60, lambda time: 0.05 * (-1.0) ** round(time * 60)), humanoid.SKELETON, PART, CUT, SPAN
    )
    assert found.flutter_m is not None
    assert found.flutter_m > 0.05


def test_元の姿勢からのずれと揺れの大きさを分ける_垂れただけの鎖を揺れたと数えない(tmp_path: Path) -> None:
    found = metrics.sway(waved(tmp_path, 60, lambda _: 0.05), humanoid.SKELETON, PART, CUT, SPAN)
    assert found.offset_m == pytest.approx(0.05, rel=1e-4)
    assert found.swing_m == pytest.approx(0.0, abs=1e-6)


def stepped(time: float) -> float:
    return 0.1 if time >= 1.0 else 0.0


@pytest.mark.parametrize("event", ["reset", "teleport"])
def test_リセットと瞬間移動で区間を切る_跳びをばたつきに数えない(tmp_path: Path, event: str) -> None:
    cut = metrics.sway(waved(tmp_path / "cut", 60, stepped, {60: event}), humanoid.SKELETON, PART, CUT, SPAN)
    assert cut.flutter_m == pytest.approx(0.0, abs=1e-6)
    assert cut.swing_m == pytest.approx(0.0, abs=1e-6)
    assert cut.offset_m == pytest.approx(0.1 * math.sqrt(0.75), rel=1e-3)
    joined = metrics.sway(waved(tmp_path / "joined", 60, stepped), humanoid.SKELETON, PART, CUT, SPAN)
    assert joined.flutter_m is not None
    assert joined.flutter_m > 0.003


def test_ゆっくり流れる動きは短い区間でもばたつきに数えない_区間ごとに傾きを除く(tmp_path: Path) -> None:
    def climbing(time: float) -> float:
        return 0.2 * (time % 0.5)

    events = dict.fromkeys(range(30, 240, 30), "teleport")
    found = metrics.sway(waved(tmp_path, 60, climbing, events), humanoid.SKELETON, PART, CUT, SPAN)
    assert found.flutter_m == pytest.approx(0.0, abs=1e-6)
    assert found.swing_m == pytest.approx(0.2 * 0.5 / math.sqrt(12.0), rel=0.01)


def test_短い区間と粗い刻みではばたつきを出さない_測れないものを0と書かない(tmp_path: Path) -> None:
    trace = waved(tmp_path, 60, fine)
    assert metrics.sway(trace, humanoid.SKELETON, PART, CUT, 4.0).flutter_m is not None
    assert metrics.sway(trace, humanoid.SKELETON, PART, CUT, 4.1).flutter_m is None
    assert metrics.sway(trace, humanoid.SKELETON, PART, 30.0, SPAN).flutter_m is None
    assert metrics.sway(trace, humanoid.SKELETON, PART, 29.0, SPAN).flutter_m is not None


def test_結果のフォルダから揺れの表を出す_合否は付けない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    picked = tuple(CASES[name] for name in ("off-sway", "univrm-still", "univrm-rate-30", "univrm-sway-0"))
    monkeypatch.setattr(suite, "cases", lambda: picked)
    assert swaying.main([str(tmp_path)]) == 1
    assert "目録を読めない" in capfdbinary.readouterr().err.decode("utf-8")
    for entry in picked:
        recording = player.simulated(entry.job, player.spring_of(entry))
        store.write(tmp_path / "run" / "results" / entry.name, recording)
    assert swaying.main([str(tmp_path)]) == 0
    rows = capfdbinary.readouterr().out.decode("utf-8").splitlines()
    assert rows[2].startswith("| univrm-still | ")
    assert rows[2].endswith(" | 0 mm(0) | 0 mm(0) |")
    assert rows[3].startswith("| univrm-rate-30 | ")
    assert rows[3].endswith(" | 短くて測れない |")
    assert rows[4].startswith("| univrm-sway-0 | ")
    assert len(rows) == 7
    assert rows[-1].endswith("合否は付けていない。線は、人の良否を集めてから決める")
    with pytest.raises(Rejected, match="道具を切った実行"):
        swaying.sway(store.read(tmp_path / "run" / "results" / "off-sway"), LINES)


def test_結果のフォルダを1つだけ受ける(capfd: pytest.CaptureFixture[str]) -> None:
    assert swaying.main([]) == 2
    assert capfd.readouterr().err == "使い方: python -m yurecheck.engine.swaying <結果のフォルダ>\n"


def test_ばたつきの境と区間の長さは仮の状態で台帳にある() -> None:
    wanted = {swaying.CUT: CUT, swaying.SPAN: SPAN}
    assert {key: LINES.value(key) for key in wanted} == wanted
    assert {LINES.entries[key].state for key in wanted} == {State.PROVISIONAL}
