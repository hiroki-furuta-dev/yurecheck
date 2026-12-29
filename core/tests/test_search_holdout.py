from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.search import holdout
from yurecheck.search.holdout import Entry, Event, Member, Side, Split
from yurecheck.trace.manifest import Rejected

AXES: Mapping[str, tuple[Member, ...]] = {
    "body": (
        *(Member(f"s{number}", f"s{number}") for number in range(1, 9)),
        Member("s1-tall", "s1"),
        Member("s2-wide", "s2"),
        Member("s3-wide", "s3"),
    ),
    "motion": (
        *(Member(name, name) for name in ("walk", "spin", "hop", "bow", "run")),
        Member("walk-mirror", "walk"),
        Member("spin-fast", "spin"),
    ),
    "fps": (Member("60", "60", 60, known=True), Member("30", "30", 30), Member("120", "120", 120)),
    "scale": (Member("1.0", "1.0", 1.0, known=True), Member("0.8", "0.8", 0.8), Member("1.2", "1.2", 1.2)),
    "wind": (Member("none", "none", None, known=True), Member("side", "side", [2.0, 0.0, 0.0])),
    "gravity": (Member("down", "down", [0, -1, 0], known=True), Member("tilted", "tilted", [0.5, -0.8, 0])),
}
SEEDS = range(12)
SPLIT = holdout.split(AXES, 3, 0.4)
FROZEN = holdout.freeze(SPLIT)
PINS = {name: holdout.digest(name) for name in holdout.PINS}


def names(members: tuple[Member, ...]) -> list[str]:
    return [member.name for member in members]


@pytest.mark.parametrize("seed", SEEDS)
def test_同じ族は両側にまたがらず_全部がどちらかに1回だけ入る(seed: int) -> None:
    found = holdout.split(AXES, seed, 0.4)
    for axis, members in AXES.items():
        both = found.axes[axis]
        assert not {one.family for one in both.learn} & {one.family for one in both.holdout}
        assert sorted(names((*both.learn, *both.holdout))) == sorted(names(members))
        assert both.learn and both.holdout
    assert len({one.family for one in found.axes["body"].holdout}) == 3


def test_同じ種なら渡す順によらず同じ分け方_種が違えば違う分け方() -> None:
    turned = {axis: members[::-1] for axis, members in reversed(list(AXES.items()))}
    assert holdout.freeze(holdout.split(turned, 3, 0.4)) == FROZEN
    assert len({tuple(names(holdout.split(AXES, seed, 0.4).axes["body"].holdout)) for seed in SEEDS}) > 5


def test_学習側に固定した族は_どの種でも取り置きに入らない() -> None:
    for seed in SEEDS:
        found = holdout.split(AXES, seed, 0.9)
        for axis in ("fps", "scale", "wind", "gravity"):
            assert not any(one.known for one in found.axes[axis].holdout)
    body = holdout.sides("body", (*AXES["body"], Member("s1-base", "s1", known=True)), 0, 1.0)
    assert names(body.learn) == ["s1", "s1-base", "s1-tall"]
    assert names(holdout.sides("fps", AXES["fps"], 0, 1.0).holdout) == ["120", "30"]


@pytest.mark.parametrize(
    ("members", "why"),
    [
        ((Member("a", "a"), Member("b", "a")), "族が足りず"),
        ((Member("a", "a", known=True),), "族が足りず"),
        ((), "族が足りず"),
        ((Member("a", "a"), Member("a", "b")), "同じ名前が2回ある: a。"),
        ((Member("a", ""), Member("b", "b")), "名前か族が空"),
        ((Member("", "a"), Member("b", "b")), "名前か族が空"),
    ],
)
def test_両側に分けられない軸と_紛れる名前は拒む(members: tuple[Member, ...], why: str) -> None:
    with pytest.raises(Rejected, match=rf"motion .*{why}.*直し方: "):
        holdout.split({**AXES, "motion": members}, 0, 0.4)


def test_軸の抜けと割合の誤りは拒む() -> None:
    with pytest.raises(Rejected, match=r"決まりと違う。直し方: body, motion, fps, scale, wind, gravity"):
        holdout.split({axis: AXES[axis] for axis in ("body", "motion")}, 0, 0.4)
    for share in (0.0, -0.1, 1.1, float("nan")):
        with pytest.raises(Rejected, match=r"取り置きの割合 .*直し方: "):
            holdout.split(AXES, 0, share)


def test_1つの軸でも取り置きに入る条件は取り置き() -> None:
    known = {axis: SPLIT.axes[axis].learn[0].name for axis in holdout.AXES}
    assert holdout.side(SPLIT, known) is Side.LEARN
    for axis in holdout.AXES:
        assert holdout.side(SPLIT, {**known, axis: SPLIT.axes[axis].holdout[0].name}) is Side.HOLDOUT
    with pytest.raises(Rejected, match=r"body の s99 は、分けた中に無い。直し方: "):
        holdout.side(SPLIT, {**known, "body": "s99"})
    with pytest.raises(Rejected, match=r"条件の軸がそろっていない。直し方: "):
        holdout.side(SPLIT, {"body": "s1"})


def test_凍結した正準のJSONは読み戻せて_同じハッシュになる() -> None:
    found, kept = holdout.verified(FROZEN)
    assert found == SPLIT
    whole = jsonvalue.table(jsonvalue.parse(FROZEN))
    assert whole is not None
    assert whole["sha256"] == kept == holdout.digest(jsonvalue.canonical(whole["content"]))
    assert FROZEN == jsonvalue.canonical(whole)


def swapped(found: Split) -> Split:
    both = found.axes["body"]
    return replace(found, axes={**found.axes, "body": replace(both, learn=both.holdout, holdout=both.learn)})


def test_書き換えた凍結は_ハッシュを付け直しても拒む() -> None:
    for bad in (FROZEN.replace("0.4", "0.5"), FROZEN + "\n", FROZEN.replace(":", ": ", 1)):
        with pytest.raises(Rejected, match=r"SHA-256 と合わないか.*直し方: "):
            holdout.verified(bad)
    for found in (swapped(SPLIT), replace(SPLIT, seed=4)):
        with pytest.raises(Rejected, match=r"書いてある種から出したものと違う。直し方: "):
            holdout.verified(holdout.freeze(found))


@pytest.mark.parametrize(
    "text", ["", "[]", "{}", '{"content":1,"sha256":"a"}', holdout.sealed({}), holdout.sealed({"axes": {"body": {}}})]
)
def test_読めない凍結は拒む(text: str) -> None:
    with pytest.raises(Rejected, match="直し方: "):
        holdout.verified(text)


def test_known_が真偽でない凍結は拒む() -> None:
    inside = jsonvalue.parse(jsonvalue.canonical(holdout.content(SPLIT)).replace('"known":false', '"known":0', 1))
    with pytest.raises(Rejected, match=r"known が真偽でない。直し方: "):
        holdout.verified(holdout.sealed(inside))


def test_有限でない値は凍結できない() -> None:
    found = holdout.split({**AXES, "wind": (*AXES["wind"], Member("x", "x", float("nan")))}, 0, 0.4)
    with pytest.raises(Rejected, match=r"JSON に書けない.*直し方: "):
        holdout.freeze(found)


def ticking() -> Callable[[], datetime]:
    times = [datetime(2026, 12, 30, tzinfo=UTC) + timedelta(minutes=number) for number in range(20)]
    return lambda: times.pop(0)


def test_解封は測る前に記録し_値を足し_2回目は複数回と明示する(tmp_path: Path) -> None:
    path, clock, kept = tmp_path / "logs" / "one" / "holdout_log.jsonl", ticking(), holdout.verified(FROZEN)[1]
    assert holdout.read(path) == ()

    def measure(found: Split) -> dict[str, float]:
        assert found == SPLIT
        assert [one.event for one in holdout.read(path)][-1] is Event.OPENED
        return {"rate": 0.25, "depth": 0.5}

    first = holdout.opened(path, FROZEN, PINS, measure, clock)
    assert (first.number, first.values, first.at) == (1, {"rate": 0.25, "depth": 0.5}, "2026-12-30T00:01:00+00:00")
    once = holdout.report(holdout.read(path), kept)
    assert once.startswith(f"取り置き {kept[:12]} を開けた回数: 1 回\n")
    assert f"、パッチ {PINS['patch'][:12]}): " in once
    assert "複数回" not in once
    assert "depth 0.5、rate 0.25" in once
    assert holdout.opened(path, FROZEN, PINS, measure, clock).number == 2
    found = holdout.read(path)
    assert [(one.event, one.number) for one in found] == [
        (Event.OPENED, 1),
        (Event.MEASURED, 1),
        (Event.OPENED, 2),
        (Event.MEASURED, 2),
    ]
    assert found[1] == first
    twice = holdout.report(found, kept)
    assert "開けた回数: 2 回\n**複数回測った。**" in twice
    assert "- 2 回目(2026-12-30T00:02:00+00:00、" in twice


def test_測る途中で落ちても_有限でない値でも_開けた回数に数える(tmp_path: Path) -> None:
    path, kept = tmp_path / "holdout_log.jsonl", holdout.verified(FROZEN)[1]

    def fail(_: Split) -> dict[str, float]:
        raise OSError("止まった")

    with pytest.raises(OSError, match="止まった"):
        holdout.opened(path, FROZEN, PINS, fail)
    with pytest.raises(Rejected, match=r"有限でない数がある。直し方: "):
        holdout.opened(path, FROZEN, PINS, lambda _: {"rate": float("inf")})
    text = holdout.report(holdout.read(path), kept)
    assert "開けた回数: 2 回" in text
    assert text.count("開けたが、値の記録が無い") == 2


def test_別の取り置きの回数は混ぜない(tmp_path: Path) -> None:
    path = tmp_path / "holdout_log.jsonl"
    other = holdout.freeze(holdout.split(AXES, 4, 0.4))
    for frozen in (FROZEN, other):
        assert holdout.opened(path, frozen, PINS, lambda _: {"rate": 1.0}).number == 1
    for frozen in (FROZEN, other):
        assert "開けた回数: 1 回" in holdout.report(holdout.read(path), holdout.verified(frozen)[1])


ENTRY = Entry(Event.OPENED, holdout.digest("x"), 1, "2026-12-30T00:00:00+00:00", PINS)
CLOSED = replace(ENTRY, event=Event.MEASURED)


@pytest.mark.parametrize(
    "bad",
    [
        replace(ENTRY, at="2026-12-30T00:00:00"),
        replace(ENTRY, at="昨日"),
        replace(ENTRY, holdout_sha256="abc"),
        replace(ENTRY, pins={**PINS, "patch": "x"}),
        replace(ENTRY, pins={name: PINS[name] for name in holdout.PINS[1:]}),
    ],
)
def test_形の合わない記録は書かない(tmp_path: Path, bad: Entry) -> None:
    path = tmp_path / "holdout_log.jsonl"
    with pytest.raises(Rejected, match="解封の記録"):
        holdout.append(path, bad)
    assert not path.exists()


@pytest.mark.parametrize(
    "entries",
    [
        [replace(ENTRY, number=2)],
        [ENTRY, ENTRY],
        [CLOSED],
        [ENTRY, CLOSED, CLOSED],
        [ENTRY, replace(CLOSED, number=2)],
        [ENTRY, replace(CLOSED, pins={**PINS, "patch": holdout.digest("別")})],
    ],
)
def test_消したか並べ替えた記録は拒む(tmp_path: Path, entries: list[Entry]) -> None:
    path = tmp_path / "holdout_log.jsonl"
    for one in entries:
        holdout.append(path, one)
    with pytest.raises(Rejected, match=rf"の {len(entries)} 行目: 解封の番号が続いていない.*直し方: "):
        holdout.read(path)


def test_書きかけか読めない記録は拒む(tmp_path: Path) -> None:
    path = tmp_path / "holdout_log.jsonl"
    line = jsonvalue.canonical(holdout.table(ENTRY))
    for text, why in (
        (line + line[:20], "改行で終わっていない"),
        ("{}\n", "1 行目: 解封の記録を読めない"),
        (line.replace('"schema":"yure', '"schema":"other'), "1 行目: 解封の記録の形が決まりと違う"),
        (line.replace("{", '{"extra":1,', 1), "1 行目: 解封の記録の形が決まりと違う"),
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(Rejected, match=why):
            holdout.read(path)
    path.write_bytes(b"\xff\n")
    with pytest.raises(Rejected, match="UTF-8 の JSONL"):
        holdout.read(path)


def test_時計の既定は時差つきの今() -> None:
    assert holdout.now().tzinfo is UTC
