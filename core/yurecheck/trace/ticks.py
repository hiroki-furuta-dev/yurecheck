from collections.abc import Mapping
from dataclasses import dataclass

from yurecheck.ext import jsonvalue, schema
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace import manifest
from yurecheck.trace.verdict import Finding


@dataclass(frozen=True)
class Ledger:
    rows: tuple[Mapping[str, Json], ...]
    findings: tuple[Finding, ...]


def row(text: str, rules: Mapping[str, Json]) -> Mapping[str, Json] | str:
    try:
        found = jsonvalue.table(jsonvalue.parse(text))
    except jsonvalue.MalformedJson as error:
        return str(error)
    if found is None:
        return "行が表でない"
    problems = schema.violations(rules, found)
    return found if not problems else problems[0]


def order_finding(where: str, tick: int, seen: set[int], expected: int | None) -> Finding | None:
    if tick in seen:
        return Finding("tick-duplicate", where, f"刻み {tick} が2回ある")
    if expected is not None and tick > expected:
        return Finding("tick-gap", where, f"刻み {expected} から {tick - 1} が抜けている")
    if expected is not None and tick < expected:
        return Finding("tick-order", where, f"刻み {tick} が、後の刻み {expected - 1} より後ろにある")
    return None


def read(text: str, frames: int) -> Ledger:
    rules = manifest.load_schema(manifest.TICK_SCHEMA)
    rows: list[Mapping[str, Json]] = []
    findings: list[Finding] = []
    seen: set[int] = set()
    expected: int | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        where = f"tick.jsonl:{number}"
        found = row(line, rules)
        if isinstance(found, str):
            findings.append(Finding("tick-malformed", where, found))
            continue
        tick = jsonvalue.integer(found, "tick")
        problem = order_finding(where, tick, seen, expected)
        if problem is not None:
            findings.append(problem)
        seen.add(tick)
        expected = max(tick + 1, expected or 0)
        rows.append(found)
    if len(rows) != frames:
        findings.append(
            Finding("tick-count", "tick.jsonl", f"刻みの行が {len(rows)} 件で、目録のフレーム数 {frames} と違う")
        )
    return Ledger(tuple(rows), tuple(findings))
