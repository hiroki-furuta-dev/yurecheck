import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace.manifest import Rejected

SCHEMA_ID = "yurecheck.rating/1.0.0"
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RATER_ID = re.compile(r"[A-Za-z]?[0-9]{1,6}")
LONGEST_S = 86400
COMMON_KEYS = frozenset(
    {"schema", "session_id", "rater_id", "group", "kind", "item_id", "repeat", "answered_at", "plays", "watch_s"}
)


class Group(StrEnum):
    CREATOR = "creator"
    VIEWER = "viewer"


class Kind(StrEnum):
    SINGLE = "single"
    PAIR = "pair"


class Defect(StrEnum):
    PENETRATION = "penetration"
    FLUTTER = "flutter"
    STIFF = "stiff"
    EXCESSIVE = "excessive"
    FLOATING = "floating"
    BROKEN = "broken"
    OTHER = "other"


OWN_KEYS = {
    Kind.SINGLE: frozenset({"score", "defects", "severity", "moment_s"}),
    Kind.PAIR: frozenset({"shown", "choice"}),
}


@dataclass(frozen=True)
class Who:
    session_id: str
    rater_id: str
    group: Group


@dataclass(frozen=True)
class Viewing:
    answered_at: str
    plays: int
    watch_s: float


@dataclass(frozen=True)
class Key:
    kind: Kind
    item_id: str
    repeat: bool


@dataclass(frozen=True)
class Single:
    who: Who
    key: Key
    viewing: Viewing
    score: int | None
    defects: tuple[Defect, ...]
    severity: int | None
    moment_s: float | None


@dataclass(frozen=True)
class Pair:
    who: Who
    key: Key
    viewing: Viewing
    shown: tuple[str, str]
    choice: int | None


type Answer = Single | Pair


def chosen[Choice: StrEnum](options: type[Choice], value: Json, key: str) -> Choice:
    for option in options:
        if value == option.value:
            return option
    raise Rejected(f"{key} に使えない値がある: {value!r}。直し方: {', '.join(options)} から選ぶ")


def person(session_id: str, rater_id: str, group: Json) -> Who:
    if SESSION_ID.fullmatch(session_id) is None:
        raise Rejected(
            f"セッションの名前に使えない書き方: {session_id!r}。直し方: 英数字と _ と - だけで、64 字までで書く"
        )
    if RATER_ID.fullmatch(rater_id) is None:
        raise Rejected(
            f"評価者の番号でない: {rater_id!r}。直し方: 名前や連絡先を書かず、r01 のように、英字 0〜1 字と数字 1〜6 桁で書く"
        )
    return Who(session_id, rater_id, chosen(Group, group, "group"))


def identifier(found: Mapping[str, Json], key: str) -> str:
    value = jsonvalue.text(found, key)
    if not value:
        raise Rejected(f"{key} が空である。直し方: 目録にある ID を書く")
    return value


def flag(found: Mapping[str, Json], key: str) -> bool:
    value = found[key]
    if not isinstance(value, bool):
        raise Rejected(f"{key} が真偽値でない。直し方: true か false で書く")
    return value


def step(found: Mapping[str, Json], key: str, low: int, high: int) -> int | None:
    if found[key] is None:
        return None
    value = jsonvalue.integer(found, key)
    if not low <= value <= high:
        raise Rejected(f"{key} が範囲の外にある: {value}。直し方: {low} から {high} までの整数か null で書く")
    return value


def seconds(found: Mapping[str, Json], key: str) -> float:
    value = found[key]
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= LONGEST_S:
        raise Rejected(f"{key} が秒数でない。直し方: 0 から {LONGEST_S} までの数で書く")
    return float(value)


def moment(found: Mapping[str, Json]) -> str:
    value = jsonvalue.text(found, "answered_at")
    try:
        offset = datetime.fromisoformat(value).utcoffset()
    except ValueError:
        offset = None
    if offset != timedelta(0):
        raise Rejected(f"answered_at が UTC の時刻でない: {value!r}。直し方: 2026-01-02T03:04:05Z の形で書く")
    return value


def viewing(found: Mapping[str, Json]) -> Viewing:
    plays = jsonvalue.integer(found, "plays")
    if plays < 0:
        raise Rejected(f"plays が負である: {plays}。直し方: 再生した回数を 0 以上の整数で書く")
    return Viewing(moment(found), plays, seconds(found, "watch_s"))


def defects(found: Mapping[str, Json]) -> tuple[Defect, ...]:
    kept = tuple(chosen(Defect, item, "defects") for item in jsonvalue.sequence(found, "defects"))
    if len(set(kept)) != len(kept):
        raise Rejected("defects に同じ種類が2回ある。直し方: 1つの種類は1回だけ書く")
    return kept


def shown(found: Mapping[str, Json]) -> tuple[str, str]:
    match jsonvalue.sequence(found, "shown"):
        case [str(left), str(right)] if left and right and left != right:
            return left, right
        case _:
            raise Rejected("shown が、違う動画 2 本の組でない。直し方: [左の動画の ID, 右の動画の ID] で書く")


def same_keys(found: Mapping[str, Json], wanted: frozenset[str]) -> None:
    missing, extra = sorted(wanted - set(found)), sorted(set(found) - wanted)
    if missing:
        raise Rejected(f"必須の項目が無い: {', '.join(missing)}。直し方: 値が無いときも、項目を null で書く")
    if extra:
        raise Rejected(f"決まりに無い項目がある: {', '.join(extra)}。直し方: この項目を消す")


def assembled(found: Mapping[str, Json]) -> Answer:
    kind = chosen(Kind, found.get("kind"), "kind")
    same_keys(found, COMMON_KEYS | OWN_KEYS[kind])
    if found["schema"] != SCHEMA_ID:
        raise Rejected(f"知らない形式の版: {found['schema']!r}。直し方: schema を {SCHEMA_ID} にする")
    who = person(jsonvalue.text(found, "session_id"), jsonvalue.text(found, "rater_id"), found["group"])
    key = Key(kind, identifier(found, "item_id"), flag(found, "repeat"))
    if kind is Kind.PAIR:
        return Pair(who, key, viewing(found), shown(found), step(found, "choice", -3, 3))
    return Single(
        who,
        key,
        viewing(found),
        step(found, "score", 1, 5),
        defects(found),
        step(found, "severity", 1, 3),
        None if found["moment_s"] is None else seconds(found, "moment_s"),
    )


def answer(value: Json) -> Answer:
    found = jsonvalue.table(value)
    if found is None:
        raise Rejected("回答が表でない。直し方: 1 つの回答を 1 つの表({...})で書く")
    try:
        return assembled(found)
    except jsonvalue.MalformedJson as error:
        raise Rejected(str(error)) from error


def parse(text: str) -> Json:
    try:
        return jsonvalue.parse(text)
    except jsonvalue.MalformedJson as error:
        raise Rejected(str(error)) from error
    except (ValueError, RecursionError) as error:
        raise Rejected(f"JSON の数か入れ子が大きすぎる: {error}。直し方: 決まりの項目だけを書く") from error


def table(found: Answer) -> dict[str, Json]:
    common: dict[str, Json] = {
        "schema": SCHEMA_ID,
        "session_id": found.who.session_id,
        "rater_id": found.who.rater_id,
        "group": found.who.group.value,
        "kind": found.key.kind.value,
        "item_id": found.key.item_id,
        "repeat": found.key.repeat,
        "answered_at": found.viewing.answered_at,
        "plays": found.viewing.plays,
        "watch_s": found.viewing.watch_s,
    }
    if isinstance(found, Pair):
        return {**common, "shown": list(found.shown), "choice": found.choice}
    return {
        **common,
        "score": found.score,
        "defects": [defect.value for defect in found.defects],
        "severity": found.severity,
        "moment_s": found.moment_s,
    }


def read(path: Path) -> tuple[Answer, ...]:
    try:
        *lines, rest = path.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"回答の記録を読めない: {path}: {error}。直し方: UTF-8 の JSONL のファイルを渡す") from error
    if rest:
        raise Rejected(
            f"{path.name} の最後の行が改行で終わっていない。直し方: 書きかけの行なら消し、書き終えた行なら改行を足す"
        )
    answers: list[Answer] = []
    seen: set[tuple[Who, Key]] = set()
    for number, line in enumerate(lines, 1):
        try:
            found = answer(parse(line))
        except Rejected as error:
            raise Rejected(f"{path.name} の {number} 行目: {error}") from error
        if (found.who, found.key) in seen:
            raise Rejected(f"{path.name} の {number} 行目: 同じ課題の回答が2回ある。直し方: 片方の行を消す")
        seen.add((found.who, found.key))
        answers.append(found)
    return tuple(answers)


def append(path: Path, found: Answer) -> None:
    checked = answer(table(found))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(jsonvalue.canonical(table(checked)))
