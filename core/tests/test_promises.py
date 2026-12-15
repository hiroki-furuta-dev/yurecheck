from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import promises, thresholds
from yurecheck.judge.thresholds import State, Threshold, Thresholds
from yurecheck.synthetic import chain, scene
from yurecheck.trace import inspect, store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Judgment, Outcome, Status


def examined(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def with_array(recording: Recording, name: str, values: Values) -> Recording:
    loaded = {**recording.arrays, name: values}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


def with_tool(recording: Recording, **changed: Json) -> Recording:
    tool = {**jsonvalue.member(recording.header, "tool"), **changed}
    return replace(recording, header={**recording.header, "tool": tool})


def nudged(recording: Recording, name: str, amount: float) -> Recording:
    values = recording.arrays[name].copy()
    values[3, 5, 0, 1] += amount
    return with_array(recording, name, values)


def line(value: float) -> Thresholds:
    return Thresholds({promises.P11_LINE: Threshold(value, "m", State.PROVISIONAL, "テストの線")})


def test_道具を切った実行は骨が一次姿勢と一致する_受け口が骨を別の処理で動かしていないことを確かめる(
    tmp_path: Path,
) -> None:
    recording = scene.recording("unity", 6, 60, tool_enabled=False)
    still = promises.rigid_follow(examined(tmp_path / "still", recording), thresholds.load())
    assert still == Judgment("P11 剛体追従", Outcome.PASS, "骨と一次姿勢の差は最大 0(線は 1e-05)")
    moved = promises.rigid_follow(
        examined(tmp_path / "moved", nudged(recording, "bones/final", 3e-5)), thresholds.load()
    )
    assert moved.outcome is Outcome.FAIL
    assert moved.detail == (
        "フレーム 3 で、骨が一次姿勢から 3e-05 離れている(線は 1e-05)。"
        "直し方: 道具を切っても骨を動かしている処理(別の揺れ、拘束、補間)を受け口で止める"
    )


def test_骨と一次姿勢の差が線ちょうどなら合格にする_線は台帳から読む(tmp_path: Path) -> None:
    recording = scene.recording("unity", 6, 60, tool_enabled=False)
    trace = examined(tmp_path, nudged(recording, "bones/final", 0.25))
    assert promises.rigid_follow(trace, line(0.25)) == Judgment(
        "P11 剛体追従", Outcome.PASS, "骨と一次姿勢の差は最大 0.25(線は 0.25)"
    )
    assert promises.rigid_follow(trace, line(0.125)).outcome is Outcome.FAIL
    assert promises.rigid_follow(trace, thresholds.load()).outcome is Outcome.FAIL


def test_道具を入れた実行にはP11を当てない_揺れた骨を追従の失敗と読まない(tmp_path: Path) -> None:
    trace = examined(tmp_path, nudged(scene.recording("unity", 6, 60), "bones/final", 0.25))
    assert promises.rigid_follow(trace, thresholds.load()) == Judgment(
        "P11 剛体追従", Outcome.NOT_APPLICABLE, "道具を入れた実行。P11 は tool.enabled が false の実行で判定する"
    )


def test_計測不成立の実行では約束の試験を合否にしない_計測の失敗と道具の破綻を分ける(tmp_path: Path) -> None:
    recording = scene.recording("unity", 8, 60, tool_enabled=False, teleport_tick=3)
    sound = examined(tmp_path / "sound", recording)
    assert sound.status is Status.ESTABLISHED
    broken = replace(
        sound, findings=(Finding("tick-gap", "tick.jsonl", "抜け"), Finding("array-sha256", "bones/pos", "違う"))
    )
    label = sound.manifest.run_id[:12]
    expected = f"実行 {label} が計測不成立(array-sha256, tick-gap)。直し方: 指摘を解消した実行で判定する"
    assert promises.rigid_follow(broken, thresholds.load()) == Judgment("P11 剛体追従", Outcome.NOT_OBSERVED, expected)
    assert promises.delay(broken) == Judgment("P13 遅れ", Outcome.NOT_OBSERVED, expected)
    assert promises.determinism([sound, broken, sound]) == Judgment("P07 決定性", Outcome.NOT_OBSERVED, expected)


def test_判定に使う配列の無い実行は未観測にする_無い配列を一致と数えない(tmp_path: Path) -> None:
    sound = examined(tmp_path, scene.recording("unity", 8, 60, tool_enabled=False, teleport_tick=3))
    partial = replace(sound, arrays={name: values for name, values in sound.arrays.items() if name != "bones/final"})
    label = sound.manifest.run_id[:12]
    expected = f"実行 {label} に配列 bones/final が無い。直し方: 受け口の書き出しに足す"
    assert promises.rigid_follow(partial, thresholds.load()) == Judgment("P11 剛体追従", Outcome.NOT_OBSERVED, expected)
    assert promises.delay(partial) == Judgment("P13 遅れ", Outcome.NOT_OBSERVED, expected)
    assert promises.determinism([sound, sound, partial]) == Judgment("P07 決定性", Outcome.NOT_OBSERVED, expected)


def repeats(directory: Path, count: int) -> list[Trace]:
    return [examined(directory / str(index), scene.recording("unity", 6, 60, repeat=index)) for index in range(count)]


def test_同じ入力の反復はCPUの道具でビット一致する_一致しない道具は固定できないと分かる(tmp_path: Path) -> None:
    traces = repeats(tmp_path, 3)
    assert [trace.manifest.raw["repeat"] == traces[0].manifest.raw["repeat"] for trace in traces] == [
        True,
        False,
        False,
    ]
    assert promises.determinism(traces) == Judgment(
        "P07 決定性", Outcome.PASS, "同じ入力の 3 本で、出力の配列がビット一致した"
    )


@pytest.mark.parametrize(("which", "name"), [(1, "bones/final"), (2, "bones/pos"), (2, "bones/rot")])
def test_反復の1本で出力が1ビットでも違えば決定性は不合格_どの配列が違うかを出す(
    tmp_path: Path, which: int, name: str
) -> None:
    traces = repeats(tmp_path, 3)
    recording = scene.recording("unity", 6, 60, repeat=which)
    values = recording.arrays[name].copy()
    values[4:5, 2:3] = np.nextafter(values[4:5, 2:3], np.inf)
    traces[which] = examined(tmp_path / "changed", with_array(recording, name, values))
    assert traces[which].status is Status.ESTABLISHED
    assert promises.determinism(traces) == Judgment(
        "P07 決定性",
        Outcome.FAIL,
        f"同じ入力の 3 本で、{name} の SHA-256 が一致しない。"
        "直し方: 道具の乱数・並列の順・時計の読み方を固定する。固定できない道具は tolerance と申告する",
    )


def test_反復が3本に足りなければ決定性は未観測_2本の一致で決定的と言わない(tmp_path: Path) -> None:
    assert promises.determinism(repeats(tmp_path, 2)) == Judgment(
        "P07 決定性", Outcome.NOT_OBSERVED, "反復が 2 本。直し方: 同じ入力の実行を 3 本そろえる"
    )


def test_入力の違う実行が混ざると決定性は未観測_違う入力の差を道具の揺らぎと読まない(tmp_path: Path) -> None:
    traces = repeats(tmp_path, 3)
    traces[2] = examined(tmp_path / "other", scene.recording("unity", 6, 60, delay=1, repeat=2))
    assert promises.determinism(traces) == Judgment(
        "P07 決定性", Outcome.NOT_OBSERVED, "run_id の違う実行が混ざっている。直し方: 同じ入力の反復だけを渡す"
    )


def test_toleranceと申告した道具にはビット一致を求めない_GPUの道具は許容の幅で別に判定する(tmp_path: Path) -> None:
    traces = repeats(tmp_path, 3)
    loose = with_tool(nudged(scene.recording("unity", 6, 60, repeat=2), "bones/final", 1e-3), determinism="tolerance")
    traces[2] = examined(tmp_path / "loose", loose)
    assert promises.determinism(traces) == Judgment(
        "P07 決定性",
        Outcome.NOT_APPLICABLE,
        "道具が tolerance の申告。ビット一致でなく、許容の幅での判定の対象になる",
    )


@pytest.mark.parametrize("ticks", [0, 2])
def test_既知の衝撃への反応の刻みが目録の出力の遅れと一致する_遅れを知らずに両側の位相を比べない(
    tmp_path: Path, ticks: int
) -> None:
    trace = examined(tmp_path, scene.recording("unity", 12, 60, delay=ticks, teleport_tick=4))
    assert trace.manifest.output_delay_ticks == ticks
    assert promises.delay(trace) == Judgment(
        "P13 遅れ", Outcome.PASS, f"反応は {ticks} 刻み後に出て、目録の出力の遅れと一致した"
    )


def test_目録の出力の遅れが測った刻みと違えば不合格_申告でなく測った値を信じる(tmp_path: Path) -> None:
    recording = with_tool(scene.recording("unity", 12, 60, delay=2, teleport_tick=4), output_delay_ticks=1)
    assert promises.delay(examined(tmp_path, recording)) == Judgment(
        "P13 遅れ",
        Outcome.FAIL,
        "反応は 2 刻み後に出たが、目録の output_delay_ticks は 1。直し方: 受け口が目録に書く遅れを、測った値に合わせる",
    )


def flagged(recording: Recording, *struck: int) -> Recording:
    rows = [{**row, "teleport": index in struck} for index, row in enumerate(recording.ticks)]
    return replace(recording, ticks=rows, summary=summary.count(recording.arrays, rows))


@pytest.mark.parametrize(("struck", "count"), [((), 0), ((4, 7), 2), ((0,), 1)])
def test_衝撃の刻みが1つに決まらない実行では遅れを測らない(tmp_path: Path, struck: tuple[int, ...], count: int) -> None:
    recording = flagged(scene.recording("unity", 12, 60, teleport_tick=4), *struck)
    assert promises.delay(examined(tmp_path, recording)) == Judgment(
        "P13 遅れ",
        Outcome.NOT_OBSERVED,
        f"teleport の刻みが {count} 個、または最初の刻みにある。直し方: 2 番目以降の刻みの1つだけで、根を瞬間移動する",
    )


@pytest.mark.parametrize(
    "recording",
    [
        scene.recording("unity", 12, 60, delay=3, teleport_tick=10),
        flagged(scene.recording("unity", 12, 60), 5),
    ],
)
def test_反応が記録に出ないか衝撃が見分けられなければ遅れは未観測_遅れ0と数えない(
    tmp_path: Path, recording: Recording
) -> None:
    found = promises.delay(examined(tmp_path, recording))
    assert found.outcome is Outcome.NOT_OBSERVED
    assert found.detail.startswith("刻み ")
    assert "の衝撃が、ほかの刻みの動きと区別できないか、反応が記録の中に出ていない。" in found.detail


def test_反応の刻みは衝撃の半分を超える動きが最初に出た刻み_ほかの刻みが半分以上動いていれば測らない() -> None:
    assert promises.response((0.0, 0.1, 1.0, 0.1), (0.0, 0.1, 0.1, 1.0), 2) == 3
    assert promises.response((0.0, 0.1, 1.0, 0.1), (0.0, 0.9, 0.5, 0.51), 2) == 3
    assert promises.response((0.0, 0.1, 1.0, 0.1), (0.0, 0.1, 0.51, 1.0), 2) == 2
    assert promises.response((0.0, 0.1, 1.0, 0.1), (0.0, 0.1, 0.1, 0.1), 2) is None
    assert promises.response((0.0, 0.5, 1.0, 0.1), (0.0, 0.1, 1.0, 0.1), 2) is None
    assert promises.response((0.0, 0.1, 1.0, 0.5), (0.0, 0.1, 1.0, 0.1), 2) is None
    assert promises.response((0.0, 0.49, 1.0, 0.49), (0.0, 0.1, 1.0, 0.1), 2) == 2
    assert promises.response((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1) is None
