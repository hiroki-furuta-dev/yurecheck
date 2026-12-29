import math
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import suite
from yurecheck.engine.job import Tick, Tool
from yurecheck.ext import arrays
from yurecheck.ext.jsonvalue import Json
from yurecheck.metrics import lagging, settling
from yurecheck.metrics.breaking import Part
from yurecheck.metrics.lagging import Lag
from yurecheck.metrics.settling import Settling
from yurecheck.synthetic import humanoid, player
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

type Wave = Callable[[float], float]
BONES = humanoid.SKELETON
PART = Part("chain", humanoid.CHAIN)
TIP = humanoid.CHAIN[-1]
FPS = 60
FLOOR = 1e-6
SIZE = 0.05


def zero(_: float) -> float:
    return 0.0


def recorded(
    directory: Path,
    marks: Sequence[Tag],
    swing: Wave,
    given: Wave = zero,
    fps: int = FPS,
    events: dict[int, str] | None = None,
    second: Wave = zero,
) -> Trace:
    frames = len(marks)
    entry = suite.case("still", Tool.UNIVRM, suite.STILL, [Tick(suite.standing())] * frames, fps)
    plain = player.simulated(entry.job, suite.STILL)
    points = arrays.floats(plain.arrays["bones/pos"])
    primary = arrays.floats(plain.arrays["bones/primary"])
    for frame in range(frames):
        time = frame / fps
        primary[frame, 0, 0, 3] += given(time)
        points[frame, :, 0] += given(time)
        points[frame, TIP, 2] += swing(time)
        points[frame, humanoid.CHAIN[1], 2] += second(time)
    rows: list[dict[str, Json]] = [dict(row) for row in plain.ticks]
    for frame, event in (events or {}).items():
        rows[frame][event] = True
    loaded = {
        **plain.arrays,
        "bones/pos": arrays.view(arrays.block(points, "<f4")),
        "bones/primary": primary,
        "frame_tags": arrays.of([float(tag) for tag in marks], "|u1"),
    }
    store.write(directory, replace(plain, arrays=loaded, ticks=rows, summary=summary.count(loaded, rows)))
    return store.read(directory)


def settled(trace: Trace, floor: float = FLOOR) -> tuple[Settling, ...]:
    found = settling.settle(trace, BONES, PART, floor)
    assert found is not None
    return found


def lagged(trace: Trace, floor: float = FLOOR) -> Lag:
    found = lagging.lag(trace, BONES, PART, floor)
    assert found is not None
    (only,) = found
    return only


@pytest.mark.parametrize("fps", [30, 60, 120])
@pytest.mark.parametrize("tau", [0.1, 0.25])
def test_収まりの時間は減衰の解析解に1刻みで合う_時定数とln10の積(tmp_path: Path, fps: int, tau: float) -> None:
    before = fps // 2
    marks = [Tag.MOVE] * before + [Tag.SETTLE] * fps
    trace = recorded(tmp_path, marks, lambda time: SIZE * math.exp(-(time - 0.5) / tau), fps=fps)
    (found,) = settled(trace)
    assert found.settled_s == pytest.approx(math.ceil(tau * math.log(10.0) * fps) / fps)
    assert (found.frame, found.span_s) == (before, pytest.approx(1.0))
    assert found.peak_m == pytest.approx(SIZE, rel=1e-4)


def test_振れ戻りが線を超える間は収まったと数えない_最初に線を切った時を採らない(tmp_path: Path) -> None:
    tau, hertz = 0.4, 2.0

    def ringing(time: float) -> float:
        return SIZE * math.exp(-time / tau) * math.cos(2.0 * math.pi * hertz * time)

    (found,) = settled(recorded(tmp_path, [Tag.SETTLE] * 120, ringing))
    loud = [frame for frame in range(120) if abs(ringing(frame / FPS)) > 0.1 * SIZE]
    assert loud != list(range(len(loud)))
    assert found.settled_s == pytest.approx((loud[-1] + 1) / FPS)


def test_揺れの大きさは部位の中で最も大きい骨で測る_静かな骨で薄めない(tmp_path: Path) -> None:
    trace = recorded(
        tmp_path,
        [Tag.SETTLE] * 60,
        lambda time: SIZE * math.exp(-time / 0.05),
        second=lambda time: SIZE * math.exp(-time / 0.2),
    )
    (found,) = settled(trace)
    assert found.peak_m == pytest.approx(SIZE, rel=1e-4)
    assert found.settled_s == pytest.approx(math.ceil(0.2 * math.log(10.0) * FPS) / FPS)


def test_区間の終わりまで収まらなければ時間を出さない_区間の長さを収まりの時間と書かない(tmp_path: Path) -> None:
    (found,) = settled(recorded(tmp_path, [Tag.SETTLE] * 30, lambda time: SIZE * math.exp(-time)))
    assert found.settled_s is None
    assert found.span_s == pytest.approx(0.5)
    assert found.peak_m == pytest.approx(SIZE, rel=1e-4)


def test_初めから止まっていれば0秒_丸めの大きさの揺れを未収束と数えない(tmp_path: Path) -> None:
    for name, size in (("still", 0.0), ("noise", 1e-5)):
        trace = recorded(tmp_path / name, [Tag.SETTLE] * 30, lambda time, size=size: size * math.cos(100.0 * time))
        (found,) = settled(trace, 1e-4)
        assert found.settled_s == 0.0
        assert found.peak_m == pytest.approx(size, abs=1e-6)
    (strict,) = settled(store.read(tmp_path / "noise"), 1e-7)
    assert strict.settled_s != 0.0


@pytest.mark.parametrize("event", ["reset", "teleport"])
def test_急停止の区間ごとに測る_リセットと瞬間移動でも区切る(tmp_path: Path, event: str) -> None:
    marks = [Tag.SETTLE] * 60 + [Tag.MOVE] * 30 + [Tag.SETTLE] * 30

    def swing(time: float) -> float:
        started = max(start for start in (0.0, 0.5, 1.5) if time >= start - 1e-9)
        return {0.0: 1.0, 0.5: 0.5, 1.5: 0.2}[started] * SIZE * math.exp(-(time - started) / 0.1)

    found = settled(recorded(tmp_path, marks, swing, events={30: event}))
    assert [entry.frame for entry in found] == [0, 30, 90]
    assert [entry.peak_m for entry in found] == pytest.approx([SIZE, SIZE * 0.5, SIZE * 0.2], rel=1e-3)
    assert [entry.settled_s for entry in found] == pytest.approx([14 / FPS] * 3)


def test_急停止の区間も動作の区間も無ければ測れない(tmp_path: Path) -> None:
    trace = recorded(tmp_path, [Tag.IDLE] * 30, zero)
    assert settling.settle(trace, BONES, PART, FLOOR) is None
    assert lagging.lag(trace, BONES, PART, FLOOR) is None


def sine(time: float) -> float:
    return SIZE * math.sin(2.0 * math.pi * time) if time > 0.0 else 0.0


@pytest.mark.parametrize("fps", [60, 120])
@pytest.mark.parametrize(("late", "gain"), [(0.0, 1.0), (0.1, 0.5), (0.4, 1.5)])
def test_遅れた信号の遅れと倍率を正しく測る(tmp_path: Path, fps: int, late: float, gain: float) -> None:
    trace = recorded(tmp_path, [Tag.MOVE] * 2 * fps, lambda time: gain * sine(time - late), sine, fps)
    found = lagged(trace)
    assert found.frame == fps // 4
    assert found.input_m == pytest.approx(SIZE)
    assert found.lag_s == pytest.approx(late)
    assert found.overshoot == pytest.approx(gain, rel=1e-4)


@pytest.mark.parametrize("fps", [60, 120])
@pytest.mark.parametrize("damping", [0.1, 0.4])
def test_2次遅れの段の応答は解析解に合う_遅れはπをωdで割った値(tmp_path: Path, fps: int, damping: float) -> None:
    peak_s, start = 0.25, 0.5
    turning = math.pi / peak_s
    decay = damping * turning / math.sqrt(1.0 - damping * damping)

    def step(time: float) -> float:
        return SIZE if time >= start else 0.0

    def answer(time: float) -> float:
        since = max(time - start, 0.0)
        wave = math.cos(turning * since) + decay / turning * math.sin(turning * since)
        return SIZE * (1.0 - math.exp(-decay * since) * wave)

    found = lagged(recorded(tmp_path, [Tag.MOVE] * 2 * fps, answer, step, fps))
    assert found.frame == fps // 2
    assert found.lag_s == pytest.approx(peak_s)
    over = math.exp(-math.pi * damping / math.sqrt(1.0 - damping * damping))
    assert found.overshoot == pytest.approx(1.0 + over, rel=1e-4)


def test_入力より先に山が来たら遅れは負_0に丸めない(tmp_path: Path) -> None:
    trace = recorded(tmp_path, [Tag.MOVE] * 60, lambda time: SIZE * math.sin(3.0 * math.pi * time), sine)
    assert lagged(trace).lag_s == pytest.approx(-5 / FPS)


def test_動作に続く急停止の区間の応答までつなげて測る_止まった後の山を落とさない(tmp_path: Path) -> None:
    def ramp(time: float) -> float:
        return SIZE * min(time, 0.5)

    def answer(time: float) -> float:
        return SIZE * math.exp(-(((time - 0.7) / 0.1) ** 2))

    marks = [Tag.MOVE] * 30 + [Tag.SETTLE] * 30
    assert lagged(recorded(tmp_path / "joined", marks, answer, ramp)).lag_s == pytest.approx(0.2)
    cut = recorded(tmp_path / "cut", [Tag.MOVE] * 30 + [Tag.IDLE] * 30, answer, ramp)
    assert lagging.lag(cut, BONES, PART, FLOOR) is None


def test_応答の山が無ければ遅れを出さない_入力が動かない区間は載せない(tmp_path: Path) -> None:
    marks = [Tag.MOVE] * 60
    quiet = lagged(recorded(tmp_path / "quiet", marks, zero, sine))
    assert (quiet.lag_s, quiet.overshoot) == (None, pytest.approx(0.0, abs=1e-5))
    rising = lagged(recorded(tmp_path / "rising", marks, lambda time: SIZE * time, sine))
    assert rising.lag_s is None
    assert lagging.lag(recorded(tmp_path / "fixed", marks, sine), BONES, PART, FLOOR) is None


def test_区間の始まりの位置からの動きを入力にする_瞬間移動の跳びを入力の山にしない(tmp_path: Path) -> None:
    def jumped(time: float) -> float:
        return sine(time) if time < 1.0 else 3.0 + 2.0 * sine(time - 1.0)

    def answer(time: float) -> float:
        return sine(time - 0.1) if time < 1.0 else sine(time - 1.2)

    trace = recorded(tmp_path, [Tag.MOVE] * 120, answer, jumped, events={60: "teleport"})
    found = lagging.lag(trace, BONES, PART, FLOOR)
    assert found is not None
    assert [entry.frame for entry in found] == [15, 75]
    assert [entry.lag_s for entry in found] == pytest.approx([0.1, 0.2])
    assert [entry.input_m for entry in found] == pytest.approx([SIZE, 2.0 * SIZE])
    assert [entry.overshoot for entry in found] == pytest.approx([1.0, 0.5], rel=1e-3)


@pytest.mark.parametrize(
    ("sizes", "wanted"),
    [
        ((0.0, 1.0, 3.0, 2.0, 5.0, 0.0), 2),
        ((0.0, 2.0, 1.95, 3.0, 1.0), 3),
        ((0.0, 2.0, 2.0, 2.0), 1),
        ((3.0, 1.0, 2.0, 1.0), 2),
        ((3.0, 2.0, 1.0), None),
        ((0.0, 1.0, 2.0), None),
        ((0.0, 0.05, 0.0), None),
        ((0.0, 2.0, 1.95), 1),
    ],
)
def test_最初の山は線より大きく上がって下がった所_細かな揺らぎと初めからの下りは山にしない(
    sizes: tuple[float, ...], wanted: int | None
) -> None:
    assert lagging.first_peak(sizes, 0.1) == wanted


def test_有限でない揺れは測らない(tmp_path: Path) -> None:
    trace = recorded(tmp_path, [Tag.SETTLE] * 30, lambda time: math.nan if time > 0.4 else 0.0)
    for measure in (settling.settle, lagging.lag):
        with pytest.raises(Rejected, match=r"^chain の揺れに有限でない値がある。直し方: "):
            measure(trace, BONES, PART, FLOOR)
