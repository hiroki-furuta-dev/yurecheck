import hashlib
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.trace.manifest import Rejected

SPLIT_SCHEMA = "yurecheck.holdout/1.0.0"
LOG_SCHEMA = "yurecheck.holdout-log/1.0.0"
AXES = ("body", "motion", "fps", "scale", "wind", "gravity")
PINS = ("version", "assets", "evaluator", "thresholds", "patch", "plan")
SHA256 = re.compile(r"[0-9a-f]{64}")


class Side(StrEnum):
    LEARN = "learn"
    HOLDOUT = "holdout"


class Event(StrEnum):
    OPENED = "opened"
    MEASURED = "measured"


@dataclass(frozen=True)
class Member:
    name: str
    family: str
    value: Json = None
    known: bool = False


@dataclass(frozen=True)
class Sides:
    learn: tuple[Member, ...]
    holdout: tuple[Member, ...]


@dataclass(frozen=True)
class Split:
    seed: int
    share: float
    axes: Mapping[str, Sides]


@dataclass(frozen=True)
class Entry:
    event: Event
    holdout_sha256: str
    number: int
    at: str
    pins: Mapping[str, str]
    values: Mapping[str, float] = field(default_factory=dict[str, float])


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sides(name: str, members: Sequence[Member], seed: int, share: float) -> Sides:
    repeated = sorted(member for member, count in Counter(found.name for found in members).items() if count > 1)
    if repeated:
        raise Rejected(f"{name} に同じ名前が2回ある: {', '.join(repeated)}。直し方: 1つずつ別の名前にする")
    if not all(found.name and found.family for found in members):
        raise Rejected(f"{name} に、名前か族が空の要素がある。直し方: 近い変種には同じ族の名前を書く")
    known = {found.family for found in members if found.known}
    free = {found.family for found in members} - known
    count = max(1, round(share * len(free)))
    if not free or (count == len(free) and not known):
        raise Rejected(
            f"{name} の族が足りず、学習側と取り置き側の両方に分けられない。"
            "直し方: 族を2つ以上にし、学習側に固定する族(known)のほかに1つ以上残す"
        )
    kept = frozenset(sorted(free, key=lambda family: digest(f"{seed}/{name}/{family}"))[:count])
    placed = sorted(members, key=lambda found: found.name)
    return Sides(
        tuple(found for found in placed if found.family not in kept),
        tuple(found for found in placed if found.family in kept),
    )


def split(axes: Mapping[str, Sequence[Member]], seed: int, share: float) -> Split:
    if set(axes) != set(AXES):
        raise Rejected(
            f"取り置きの軸が {', '.join(sorted(axes))} で、決まりと違う。直し方: {', '.join(AXES)} を全部渡す"
        )
    if not 0.0 < share <= 1.0:
        raise Rejected(f"取り置きの割合 {share} が 0 より大きく 1 以下でない。直し方: 族のうち取り置く割合を書く")
    return Split(seed, share, {name: sides(name, axes[name], seed, share) for name in AXES})


def side(found: Split, picked: Mapping[str, str]) -> Side:
    if set(picked) != set(AXES):
        raise Rejected(f"条件の軸がそろっていない。直し方: {', '.join(AXES)} の名前を1つずつ渡す")
    held = False
    for axis, name in picked.items():
        both = found.axes[axis]
        if name not in {member.name for member in (*both.learn, *both.holdout)}:
            raise Rejected(f"{axis} の {name} は、分けた中に無い。直し方: 凍結した一覧にある名前を渡す")
        held = held or name in {member.name for member in both.holdout}
    return Side.HOLDOUT if held else Side.LEARN


def rows(members: Sequence[Member]) -> list[Json]:
    return [
        {"name": found.name, "family": found.family, "value": found.value, "known": found.known} for found in members
    ]


def content(found: Split) -> dict[str, Json]:
    return {
        "schema": SPLIT_SCHEMA,
        "seed": found.seed,
        "share": found.share,
        "axes": {
            name: {Side.LEARN.value: rows(both.learn), Side.HOLDOUT.value: rows(both.holdout)}
            for name, both in found.axes.items()
        },
    }


def sealed(inside: Json) -> str:
    try:
        return jsonvalue.canonical({"content": inside, "sha256": digest(jsonvalue.canonical(inside))})
    except ValueError as error:
        raise Rejected(f"凍結する内容を JSON に書けない: {error}。直し方: 値を有限の数にする") from error


def unsealed(text: str) -> tuple[Mapping[str, Json], str]:
    try:
        whole = jsonvalue.table(jsonvalue.parse(text)) or {}
        inside, kept = jsonvalue.member(whole, "content"), jsonvalue.text(whole, "sha256")
    except MalformedJson as error:
        raise Rejected(f"凍結したファイルを読めない: {error}") from error
    if digest(jsonvalue.canonical(inside)) != kept or jsonvalue.canonical(whole) != text:
        raise Rejected(
            "凍結した内容が SHA-256 と合わないか、正準の JSON でない。"
            "直し方: 凍結したときのファイルに戻す(中身を変えるなら、新しい種で新しい取り置きを作る)"
        )
    return inside, kept


def member(found: Mapping[str, Json]) -> Member:
    known = found.get("known")
    if not isinstance(known, bool):
        raise MalformedJson("known が真偽でない。直し方: true か false で書く")
    return Member(jsonvalue.text(found, "name"), jsonvalue.text(found, "family"), found.get("value"), known)


def freeze(found: Split) -> str:
    return sealed(content(found))


def verified(text: str) -> tuple[Split, str]:
    inside, kept = unsealed(text)
    try:
        listed = jsonvalue.member(inside, "axes")
        axes = {
            name: [member(row) for part in Side for row in jsonvalue.tables(jsonvalue.member(listed, name), part.value)]
            for name in listed
        }
        found = split(axes, jsonvalue.integer(inside, "seed"), jsonvalue.number(inside, "share", math.nan))
    except MalformedJson as error:
        raise Rejected(f"取り置きの内容を読めない: {error}") from error
    if jsonvalue.canonical(content(found)) != jsonvalue.canonical(inside):
        raise Rejected(
            "取り置きの分け方が、書いてある種から出したものと違う。"
            "直し方: 手で入れ替えず、split と freeze で作ったファイルを使う"
        )
    return found, kept


def table(found: Entry) -> dict[str, Json]:
    return {
        "schema": LOG_SCHEMA,
        "event": found.event.value,
        "holdout_sha256": found.holdout_sha256,
        "number": found.number,
        "at": found.at,
        "pins": dict(found.pins),
        "values": dict(found.values),
    }


def entry(text: str) -> Entry:
    try:
        found = jsonvalue.table(jsonvalue.parse(text)) or {}
        pins, values = jsonvalue.member(found, "pins"), jsonvalue.member(found, "values")
        made = Entry(
            Event(jsonvalue.text(found, "event")),
            jsonvalue.text(found, "holdout_sha256"),
            jsonvalue.integer(found, "number"),
            jsonvalue.text(found, "at"),
            {name: jsonvalue.text(pins, name) for name in pins},
            {name: jsonvalue.number(values, name, math.nan) for name in values},
        )
        aware = datetime.fromisoformat(made.at).tzinfo is not None
    except ValueError as error:
        raise Rejected(f"解封の記録を読めない: {error}") from error
    hashes = (made.holdout_sha256, *made.pins.values())
    if (
        found.get("schema") != LOG_SCHEMA
        or set(found) != set(table(made))
        or set(made.pins) != set(PINS)
        or not all(SHA256.fullmatch(value) for value in hashes)
        or not aware
    ):
        raise Rejected(
            "解封の記録の形が決まりと違う。"
            f"直し方: 時差つきの時刻と、{', '.join(PINS)} の SHA-256(小文字の16進 64 字)を全部書く"
        )
    return made


def read(path: Path) -> tuple[Entry, ...]:
    if not path.exists():
        return ()
    try:
        *lines, rest = path.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"解封の記録を読めない: {path}: {error}。直し方: UTF-8 の JSONL を渡す") from error
    if rest:
        raise Rejected(f"{path.name} の最後の行が改行で終わっていない。直し方: 書きかけの行を確かめて直す")
    found: list[Entry] = []
    for number, line in enumerate(lines, 1):
        try:
            made = entry(line)
        except Rejected as error:
            raise Rejected(f"{path.name} の {number} 行目: {error}") from error
        same = [one for one in found if one.holdout_sha256 == made.holdout_sha256]
        opened = {one.number: one.pins for one in same if one.event is Event.OPENED}
        closed = {one.number for one in same if one.event is Event.MEASURED}
        if (
            made.number != len(opened) + 1
            if made.event is Event.OPENED
            else opened.get(made.number) != made.pins or made.number in closed
        ):
            raise Rejected(
                f"{path.name} の {number} 行目: 解封の番号が続いていないか、開けた記録と合わない。"
                "直し方: 行を消したり並べ替えたりせず、書かれたままの記録を渡す"
            )
        found.append(made)
    return tuple(found)


def append(path: Path, found: Entry) -> None:
    checked = entry(jsonvalue.canonical(table(found)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(jsonvalue.canonical(table(checked)))


def now() -> datetime:
    return datetime.now(UTC)


def opened(
    path: Path,
    frozen: str,
    pins: Mapping[str, str],
    measure: Callable[[Split], Mapping[str, float]],
    clock: Callable[[], datetime] = now,
) -> Entry:
    found, kept = verified(frozen)
    before = runs(read(path), kept)
    number = len(before) + 1
    append(path, Entry(Event.OPENED, kept, number, clock().isoformat(), pins))
    values = measure(found)
    if not all(math.isfinite(value) for value in values.values()):
        raise Rejected("取り置きで測った値に有限でない数がある。直し方: 測れなかった行は、数でなく失敗の数として渡す")
    closed = Entry(Event.MEASURED, kept, number, clock().isoformat(), pins, values)
    append(path, closed)
    return closed


def runs(found: Sequence[Entry], kept: str) -> tuple[Entry, ...]:
    return tuple(one for one in found if one.holdout_sha256 == kept and one.event is Event.OPENED)


def report(found: Sequence[Entry], kept: str) -> str:
    times = runs(found, kept)
    results = {one.number: one.values for one in found if one.holdout_sha256 == kept and one.event is Event.MEASURED}
    lines = [f"取り置き {kept[:12]} を開けた回数: {len(times)} 回"]
    if len(times) > 1:
        lines.append("**複数回測った。** 2 回目からの値は、取り置きを見た後の値なので、未知の条件の成績として扱わない")
    for one in times:
        values = results.get(one.number)
        shown = (
            "開けたが、値の記録が無い"
            if values is None
            else "、".join(f"{name} {value:.4g}" for name, value in sorted(values.items()))
        )
        lines.append(f"- {one.number} 回目({one.at}、パッチ {one.pins['patch'][:12]}): {shown}")
    return "\n".join(lines) + "\n"
