from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import jsonvalue, schema
from yurecheck.ext.jsonvalue import Json

SCHEMA_ID = "yurecheck.trace/1.0.0"
SCHEMAS = Path(__file__).resolve().parents[3] / "schemas"
MANIFEST_SCHEMA = SCHEMAS / "trace-1.0.0" / "manifest.schema.json"
TICK_SCHEMA = SCHEMAS / "trace-1.0.0" / "tick.schema.json"
SUMMARY_SCHEMA = SCHEMAS / "trace-1.0.0" / "engine_summary.schema.json"
SHOWN = 5


class Rejected(Exception):
    pass


@dataclass(frozen=True)
class Chunk:
    path: str
    first_row: int
    rows: int
    sha256: str


@dataclass(frozen=True)
class ArraySpec:
    dtype: str
    shape: tuple[int, ...]
    chunks: tuple[Chunk, ...]


@dataclass(frozen=True)
class FileRecord:
    sha256: str
    size: int


@dataclass(frozen=True)
class Manifest:
    raw: Mapping[str, Json]
    frames: int
    dt_num: int
    dt_den: int
    asset_sha256: str
    engine_to_canonical: tuple[tuple[float, ...], ...]
    winding_reversed: bool
    coordinate_map_sha256: str
    run_id: str
    engine_name: str
    tool_enabled: bool
    tool_determinism: str
    output_delay_ticks: int
    reference_library_sha256: str | None
    receiver_commit: str
    motion_mode: str
    arrays: Mapping[str, ArraySpec]
    files: Mapping[str, FileRecord]


def chunk(found: Json) -> Chunk:
    entry = jsonvalue.table(found) or {}
    return Chunk(
        jsonvalue.text(entry, "path"),
        jsonvalue.integer(entry, "first_row"),
        jsonvalue.integer(entry, "rows"),
        jsonvalue.text(entry, "sha256"),
    )


def array_spec(found: Mapping[str, Json]) -> ArraySpec:
    shape = tuple(size for size in jsonvalue.sequence(found, "shape") if isinstance(size, int))
    return ArraySpec(jsonvalue.text(found, "dtype"), shape, tuple(map(chunk, jsonvalue.sequence(found, "chunks"))))


def typed(raw: Mapping[str, Json]) -> Manifest:
    arrays = jsonvalue.member(raw, "arrays")
    files = jsonvalue.member(raw, "files")
    tick = jsonvalue.member(raw, "tick")
    coordinates = jsonvalue.member(raw, "coordinates")
    tool = jsonvalue.member(raw, "tool")
    return Manifest(
        raw,
        jsonvalue.integer(tick, "frames"),
        jsonvalue.integer(tick, "dt_num"),
        jsonvalue.integer(tick, "dt_den"),
        jsonvalue.text(jsonvalue.member(raw, "asset"), "sha256"),
        jsonvalue.matrix(coordinates, "engine_to_canonical"),
        coordinates.get("winding_reversed") is True,
        jsonvalue.text(jsonvalue.member(raw, "measurement"), "coordinate_map_sha256"),
        jsonvalue.text(jsonvalue.member(raw, "run"), "run_id"),
        jsonvalue.text(jsonvalue.member(raw, "engine"), "name"),
        tool.get("enabled") is True,
        jsonvalue.text(tool, "determinism"),
        jsonvalue.integer(tool, "output_delay_ticks"),
        library if isinstance(library := tool.get("reference_library_sha256"), str) else None,
        jsonvalue.text(jsonvalue.member(raw, "receiver"), "commit"),
        jsonvalue.text(jsonvalue.member(raw, "motion"), "mode"),
        {name: array_spec(jsonvalue.member(arrays, name)) for name in arrays},
        {
            name: FileRecord(jsonvalue.text(record, "sha256"), jsonvalue.integer(record, "bytes"))
            for name, record in ((name, jsonvalue.member(files, name)) for name in files)
        },
    )


def load_schema(path: Path) -> Mapping[str, Json]:
    found = jsonvalue.table(jsonvalue.parse(path.read_text(encoding="utf-8")))
    if found is None:
        raise Rejected(f"スキーマが表でない: {path}。直し方: schemas/ を、検査を通った版に戻す")
    return found


def load(text: str) -> Manifest:
    try:
        raw = jsonvalue.table(jsonvalue.parse(text))
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"目録を読めない: {error}") from error
    if raw is None:
        raise Rejected("目録が表でない。直し方: 目録を JSON の表({...})で書く")
    if raw.get("schema") != SCHEMA_ID:
        raise Rejected(
            f"目録の版が対応していない: {raw.get('schema')!r}。直し方: schema に {SCHEMA_ID} を書き、その版の形で書き出す"
        )
    problems = schema.violations(load_schema(MANIFEST_SCHEMA), raw)
    if problems:
        rest = f"(ほか {len(problems) - SHOWN} 件)" if len(problems) > SHOWN else ""
        raise Rejected(
            f"目録がスキーマに合わない: {'; '.join(problems[:SHOWN])}{rest}。"
            f"直し方: {MANIFEST_SCHEMA.relative_to(SCHEMAS.parent).as_posix()} の形に合わせて、受け口の書き出しを直す"
        )
    return typed(raw)
