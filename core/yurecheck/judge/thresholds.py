from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from yurecheck.ext import jsonvalue, schema
from yurecheck.trace import manifest
from yurecheck.trace.manifest import Rejected

LEDGER = manifest.SCHEMAS.parent / "ledgers" / "thresholds.json"
LEDGER_SCHEMA = manifest.SCHEMAS / "ledger-1.0.0" / "thresholds.schema.json"


class State(Enum):
    PROVISIONAL = "provisional"
    FROZEN = "frozen"


@dataclass(frozen=True)
class Threshold:
    value: float
    unit: str
    state: State
    basis: str


@dataclass(frozen=True)
class Thresholds:
    entries: Mapping[str, Threshold]

    def value(self, key: str) -> float:
        if key not in self.entries:
            raise Rejected(
                f"しきい値の台帳に {key} が無い。直し方: ledgers/thresholds.json に、値・単位・状態(provisional か frozen)・根拠を足す"
            )
        return self.entries[key].value


def threshold(found: Mapping[str, jsonvalue.Json]) -> Threshold:
    value = found.get("value")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise Rejected("しきい値の value が数でない。直し方: value を数で書く")
    return Threshold(
        float(value),
        jsonvalue.text(found, "unit"),
        State(jsonvalue.text(found, "state")),
        jsonvalue.text(found, "basis"),
    )


def load(path: Path = LEDGER) -> Thresholds:
    try:
        raw = jsonvalue.table(jsonvalue.parse(path.read_text(encoding="utf-8")))
    except (OSError, jsonvalue.MalformedJson) as error:
        raise Rejected(f"しきい値の台帳を読めない: {path}: {error}") from error
    problems = schema.violations(manifest.load_schema(LEDGER_SCHEMA), raw)
    if raw is None or problems:
        raise Rejected(
            f"しきい値の台帳がスキーマに合わない: {'; '.join(problems[:3])}。"
            "直し方: schemas/ledger-1.0.0/thresholds.schema.json の形に合わせる"
        )
    entries = jsonvalue.member(raw, "entries")
    return Thresholds({key: threshold(jsonvalue.member(entries, key)) for key in entries})
