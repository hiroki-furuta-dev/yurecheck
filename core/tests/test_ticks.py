from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import scene
from yurecheck.trace import store, ticks
from yurecheck.trace.verdict import Finding, Status

Row = Mapping[str, Json]


def rows(*numbers: int) -> list[Row]:
    source = scene.recording("unity", 1, 60).ticks[0]
    return [{**source, "tick": number} for number in numbers]


def text(found: Sequence[Row]) -> str:
    return "".join(jsonvalue.canonical(row) for row in found)


def test_刻みの番号に抜けや重複があれば計測不成立_欠けたフレームを詰めて数えない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    store.write(tmp_path / "ok", recording)
    assert store.read(tmp_path / "ok").status is Status.ESTABLISHED
    store.write(tmp_path / "gap", replace(recording, ticks=rows(0, 1, 3, 4)))
    gap = store.read(tmp_path / "gap")
    assert gap.status is Status.NOT_ESTABLISHED
    assert gap.findings == (Finding("tick-gap", "tick.jsonl:3", "刻み 2 から 2 が抜けている"),)
    store.write(tmp_path / "twice", replace(recording, ticks=rows(0, 1, 1, 2)))
    twice = store.read(tmp_path / "twice")
    assert twice.status is Status.NOT_ESTABLISHED
    assert twice.findings == (Finding("tick-duplicate", "tick.jsonl:3", "刻み 1 が2回ある"),)


def test_続いた番号の刻みは指摘なしで行を返す_途中の番号から始まってもよい() -> None:
    found = ticks.read(text(rows(10, 11, 12)), 3)
    assert found.findings == ()
    assert [row["tick"] for row in found.rows] == [10, 11, 12]
    assert ticks.read(text(rows(0)), 1).findings == ()


def test_抜けは抜けた範囲を出す() -> None:
    assert ticks.read(text(rows(0, 5, 6)), 3).findings == (
        Finding("tick-gap", "tick.jsonl:2", "刻み 1 から 4 が抜けている"),
    )


def test_順の入れ替わった刻みは計測不成立_時刻の順を並べ替えて読まない() -> None:
    assert ticks.read(text(rows(0, 2, 1, 3)), 4).findings == (
        Finding("tick-gap", "tick.jsonl:2", "刻み 1 から 1 が抜けている"),
        Finding("tick-order", "tick.jsonl:3", "刻み 1 が、後の刻み 2 より後ろにある"),
    )
    assert ticks.read(text(rows(5, 4)), 2).findings == (
        Finding("tick-order", "tick.jsonl:2", "刻み 4 が、後の刻み 5 より後ろにある"),
    )


def test_重複は後ろの行でも見つける() -> None:
    assert ticks.read(text(rows(0, 1, 2, 0)), 4).findings == (
        Finding("tick-duplicate", "tick.jsonl:4", "刻み 0 が2回ある"),
    )


def test_刻みの行の数が目録のフレーム数と違えば計測不成立() -> None:
    assert ticks.read(text(rows(0, 1, 2)), 4).findings == (
        Finding("tick-count", "tick.jsonl", "刻みの行が 3 件で、目録のフレーム数 4 と違う"),
    )
    assert ticks.read("", 1).findings == (
        Finding("tick-count", "tick.jsonl", "刻みの行が 0 件で、目録のフレーム数 1 と違う"),
    )


def test_形の違う刻みの行は計測不成立で数に入れない_読めない行を刻みとして数えない() -> None:
    good = text(rows(0))
    broken = ticks.read(good + "{\n" + "[1]\n" + text(rows(1)), 2)
    assert [(finding.code, finding.where) for finding in broken.findings] == [
        ("tick-malformed", "tick.jsonl:2"),
        ("tick-malformed", "tick.jsonl:3"),
    ]
    assert broken.findings[0].detail.startswith("JSON として読めない")
    assert broken.findings[1].detail == "行が表でない"
    assert [row["tick"] for row in broken.rows] == [0, 1]
    extra = ticks.read(text([{**rows(0)[0], "verdict": "pass"}]), 1)
    assert [finding.code for finding in extra.findings] == ["tick-malformed", "tick-count"]
    assert "'verdict' was unexpected" in extra.findings[0].detail
    assert extra.rows == ()


def test_内部の刻みは値か取れない理由のどちらかを必ず書く_取れなかったことを空欄で済ませない() -> None:
    base = rows(0)[0]
    assert (
        ticks.read(text([{**base, "inner_dts": None, "inner_missing_reason": "道具が公開していない"}]), 1).findings
        == ()
    )
    for inner, reason in ((None, None), ([1.0 / 60.0], "理由")):
        found = ticks.read(text([{**base, "inner_dts": inner, "inner_missing_reason": reason}]), 1)
        assert [finding.code for finding in found.findings] == ["tick-malformed", "tick-count"]
    missing = {key: value for key, value in base.items() if key != "primary_sha256"}
    assert "'primary_sha256' is a required property" in ticks.read(text([missing]), 1).findings[0].detail


def test_UTF8でない刻みの台帳は計測不成立(tmp_path: Path) -> None:
    store.write(tmp_path, scene.recording("unity", 2, 60))
    (tmp_path / "tick.jsonl").write_bytes(b"\xff\xfe")
    found = store.read(tmp_path)
    assert [finding.code for finding in found.findings] == ["file-sha256", "tick-malformed"]
    assert found.findings[1] == Finding("tick-malformed", "tick.jsonl", "UTF-8 として読めない")
    assert found.ticks == ()
