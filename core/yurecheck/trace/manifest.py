from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import jsonvalue, schema
from yurecheck.ext.jsonvalue import Json

SCHEMA_ID = "yurecheck.trace/1.0.0"
SCHEMAS = Path(__file__).resolve().parents[3] / "schemas"
MANIFEST_SCHEMA = SCHEMAS / "trace-1.0.0" / "manifest.schema.json"
SHOWN = 5


class Rejected(Exception):
    pass


@dataclass(frozen=True)
class Manifest:
    raw: Mapping[str, Json]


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
    return Manifest(raw)
