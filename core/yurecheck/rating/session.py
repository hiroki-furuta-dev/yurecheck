import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import record
from yurecheck.rating.record import Key, Kind
from yurecheck.trace.manifest import Rejected

SCHEMA_ID = "yurecheck.rating-catalog/1.0.0"
CATALOG = "catalog.json"
VIDEOS = "videos"
BLIND_ID = re.compile(r"[0-9a-f]{8,64}")
REPEAT_SHARE = 0.2


@dataclass(frozen=True)
class Video:
    video_id: str
    file: str
    run_id: str


@dataclass(frozen=True)
class Couple:
    pair_id: str
    videos: tuple[str, str]


@dataclass(frozen=True)
class Catalog:
    videos: tuple[Video, ...]
    couples: tuple[Couple, ...]


@dataclass(frozen=True)
class Task:
    key: Key
    videos: tuple[str, ...]


def blind(found: Mapping[str, Json], key: str) -> str:
    value = jsonvalue.text(found, key)
    if BLIND_ID.fullmatch(value) is None:
        raise Rejected(
            f"{key} が乱数の ID でない: {value!r}。直し方: 中身の分かる名前を使わず、secrets.token_hex(8) で作る"
        )
    return value


def video(found: Mapping[str, Json]) -> Video:
    file = jsonvalue.text(found, "file")
    if "/" in file or "\\" in file or "\0" in file or not file.endswith(".mp4"):
        raise Rejected(f"動画のファイル名に使えない書き方: {file!r}。直し方: {VIDEOS}/ の直下の .mp4 の名前だけを書く")
    return Video(blind(found, "video_id"), file, jsonvalue.text(found, "run_id"))


def couple(found: Mapping[str, Json], known: frozenset[str]) -> Couple:
    pair_id = blind(found, "pair_id")
    match jsonvalue.sequence(found, "videos"):
        case [str(one), str(other)] if one != other and {one, other} <= known:
            return Couple(pair_id, (one, other))
        case _:
            raise Rejected(
                f"組 {pair_id} が、目録にある違う動画 2 本でない。直し方: videos に、目録の video_id を 2 つ書く"
            )


def unique(names: Sequence[str], key: str) -> None:
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise Rejected(f"同じ {key} が2回ある: {', '.join(repeated)}。直し方: 1つずつ違う ID にする")


def catalog(value: Json) -> Catalog:
    found = jsonvalue.table(value)
    if found is None or found.get("schema") != SCHEMA_ID:
        raise Rejected(f"課題の目録の形式が違う。直し方: 表({{...}})で書き、schema を {SCHEMA_ID} にする")
    try:
        videos = tuple(video(row) for row in jsonvalue.tables(found, "videos"))
        known = frozenset(item.video_id for item in videos)
        couples = tuple(couple(row, known) for row in jsonvalue.tables(found, "pairs"))
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"課題の目録の形が違う: {error}") from error
    if not videos:
        raise Rejected("課題の目録に動画が無い。直し方: videos に 1 本以上の動画を書く")
    unique([item.video_id for item in videos], "video_id")
    unique([item.pair_id for item in couples], "pair_id")
    return Catalog(videos, couples)


def load(directory: Path) -> Catalog:
    path = directory / CATALOG
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(
            f"課題の目録を読めない: {path}: {error}。直し方: 課題のディレクトリに {CATALOG} を置く"
        ) from error
    return catalog(record.parse(text))


def files(directory: Path, found: Catalog) -> dict[str, Path]:
    home = (directory / VIDEOS).resolve()
    paths = {item.video_id: (home / item.file).resolve() for item in found.videos}
    for item in found.videos:
        path = paths[item.video_id]
        if path.parent != home or not path.is_file():
            raise Rejected(f"動画が {VIDEOS}/ に無い: {item.file}。直し方: リンクでなく、動画のファイルそのものを置く")
    return paths


def usual_repeats(found: Catalog) -> int:
    return math.ceil(len(found.videos) * REPEAT_SHARE)


def assemble(found: Catalog, seed: int | str, repeats: int) -> tuple[Task, ...]:
    if not 0 <= repeats <= len(found.videos):
        raise Rejected(
            f"再提示の数が範囲の外にある: {repeats}。直し方: 0 から、動画の数の {len(found.videos)} までにする"
        )
    chance = random.Random(seed)
    order = sorted(item.video_id for item in found.videos)
    chance.shuffle(order)
    again = order[:repeats]
    chance.shuffle(again)
    if again and again[0] == order[-1]:
        again.append(again.pop(0))
    couples = sorted(found.couples, key=lambda item: item.pair_id)
    chance.shuffle(couples)
    compared: list[Task] = []
    for item in couples:
        one, other = sorted(item.videos)
        sides = (one, other) if chance.random() < 0.5 else (other, one)
        compared.append(Task(Key(Kind.PAIR, item.pair_id, False), sides))
    return (
        *(Task(Key(Kind.SINGLE, name, False), (name,)) for name in order),
        *(Task(Key(Kind.SINGLE, name, True), (name,)) for name in again),
        *compared,
    )
