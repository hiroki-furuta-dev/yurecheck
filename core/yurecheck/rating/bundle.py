import hashlib
import math
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import record, session
from yurecheck.rating.session import Couple
from yurecheck.rating.tally import Verdict
from yurecheck.trace.manifest import Rejected

SCHEMA_ID = "yurecheck.rating-key/1.0.0"
ID_LENGTH = 16
GOLD = {Verdict.GOOD.value: Verdict.GOOD, Verdict.BAD.value: Verdict.BAD}


@dataclass(frozen=True)
class Origin:
    run_id: str
    body: str
    motion: str
    variant: str
    metrics: Mapping[str, float | None]
    gold: Verdict | None = None


@dataclass(frozen=True)
class Material:
    origin: Origin
    video: Path


@dataclass(frozen=True)
class Secret:
    video_id: str
    origin: Origin


@dataclass(frozen=True)
class SecretKey:
    seed: int
    videos: tuple[Secret, ...]
    couples: tuple[Couple, ...]


def blind_id(seed: int, kind: str, names: Sequence[str]) -> str:
    named = jsonvalue.canonical([seed, kind, *names])
    return hashlib.sha256(named.encode("utf-8")).hexdigest()[:ID_LENGTH]


def paired(seed: int, pair: tuple[str, str], ids: Mapping[str, str]) -> Couple:
    one, other = sorted(pair)
    if one == other or one not in ids or other not in ids:
        raise Rejected(f"組が、素材にある違う動画 2 本でない: {one}, {other}。直し方: 素材の run_id を 2 つ書く")
    left, right = sorted((ids[one], ids[other]))
    return Couple(blind_id(seed, "pair", (one, other)), (left, right))


def hidden(materials: Sequence[Material], pairs: Sequence[tuple[str, str]], seed: int) -> SecretKey:
    session.unique([item.origin.run_id for item in materials], "run_id")
    ids = {item.origin.run_id: blind_id(seed, "video", (item.origin.run_id,)) for item in materials}
    secrets = sorted(
        (Secret(ids[item.origin.run_id], item.origin) for item in materials), key=lambda item: item.video_id
    )
    couples = sorted((paired(seed, pair, ids) for pair in pairs), key=lambda item: item.pair_id)
    return SecretKey(seed, tuple(secrets), tuple(couples))


def couple_table(found: Couple) -> dict[str, Json]:
    return {"pair_id": found.pair_id, "videos": list(found.videos)}


def catalog_table(found: SecretKey) -> dict[str, Json]:
    return {
        "schema": session.SCHEMA_ID,
        "videos": [
            {"video_id": item.video_id, "file": f"{item.video_id}.mp4", "run_id": item.video_id}
            for item in found.videos
        ],
        "pairs": [couple_table(item) for item in found.couples],
    }


def key_table(found: SecretKey) -> dict[str, Json]:
    runs = {item.video_id: item.origin.run_id for item in found.videos}
    return {
        "schema": SCHEMA_ID,
        "seed": found.seed,
        "videos": [
            {
                "video_id": item.video_id,
                "run_id": item.origin.run_id,
                "body": item.origin.body,
                "motion": item.origin.motion,
                "variant": item.origin.variant,
                "metrics": dict(item.origin.metrics),
                "gold": None if item.origin.gold is None else item.origin.gold.value,
            }
            for item in found.videos
        ],
        "pairs": [{**couple_table(item), "run_ids": [runs[name] for name in item.videos]} for item in found.couples],
    }


def named(found: Mapping[str, Json], key: str) -> str:
    value = jsonvalue.text(found, key)
    if not value:
        raise Rejected(f"{key} が空である。直し方: 素材の {key} を書く")
    return value


def metric(name: str, value: Json) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise Rejected(f"指標 {name} の値が有限の数でない: {value!r}。直し方: 数で書き、測れなかった値は null で書く")
    return float(value)


def gold(value: Json) -> Verdict | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in GOLD:
        raise Rejected(f"gold に使えない値がある: {value!r}。直し方: {', '.join(GOLD)} か null で書く")
    return GOLD[value]


def secret(found: Mapping[str, Json]) -> Secret:
    metrics = {name: metric(name, value) for name, value in jsonvalue.member(found, "metrics").items()}
    origin = Origin(
        named(found, "run_id"),
        named(found, "body"),
        named(found, "motion"),
        named(found, "variant"),
        metrics,
        gold(found.get("gold")),
    )
    return Secret(session.blind(found, "video_id"), origin)


def secret_key(value: Json) -> SecretKey:
    found = jsonvalue.table(value)
    if found is None or found.get("schema") != SCHEMA_ID:
        raise Rejected(f"対応表の形式が違う。直し方: 表({{...}})で書き、schema を {SCHEMA_ID} にする")
    try:
        videos = tuple(secret(row) for row in jsonvalue.tables(found, "videos"))
        known = frozenset(item.video_id for item in videos)
        couples = tuple(session.couple(row, known) for row in jsonvalue.tables(found, "pairs"))
        seed = jsonvalue.integer(found, "seed")
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"対応表の形が違う: {error}") from error
    session.unique([item.video_id for item in videos], "video_id")
    session.unique([item.pair_id for item in couples], "pair_id")
    return SecretKey(seed, videos, couples)


def load_key(path: Path) -> SecretKey:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"対応表を読めない: {path}: {error}。直し方: 組み立てで書き出した対応表を渡す") from error
    return secret_key(record.parse(text))


def places(directory: Path, key_path: Path, materials: Sequence[Material]) -> None:
    if key_path.resolve().is_relative_to(directory.resolve()):
        raise Rejected(f"対応表の置き場が評価のディレクトリの中にある: {key_path}。直し方: 評価者に渡さない場所にする")
    if key_path.exists():
        raise Rejected(f"対応表が既にある: {key_path}。直し方: 前の評価の対応表を残し、新しい名前にする")
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise Rejected(f"評価のディレクトリが空でない: {directory}。直し方: 新しいディレクトリにする")
    for item in materials:
        if item.video.suffix != ".mp4" or not item.video.is_file():
            raise Rejected(f"素材の動画が無い: {item.video}。直し方: .mp4 の動画のファイルを渡す")


def build(
    materials: Sequence[Material], pairs: Sequence[tuple[str, str]], seed: int, directory: Path, key_path: Path
) -> SecretKey:
    key = hidden(materials, pairs, seed)
    catalog, table = catalog_table(key), key_table(key)
    session.catalog(catalog)
    secret_key(table)
    places(directory, key_path, materials)
    sources = {item.origin.run_id: item.video for item in materials}
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(jsonvalue.canonical(table), encoding="utf-8")
    videos = directory / session.VIDEOS
    videos.mkdir(parents=True)
    for item in key.videos:
        shutil.copyfile(sources[item.origin.run_id], videos / f"{item.video_id}.mp4")
    (directory / session.CATALOG).write_text(jsonvalue.canonical(catalog), encoding="utf-8")
    return key
