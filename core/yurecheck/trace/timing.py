from collections.abc import Mapping, Sequence

from yurecheck.ext.jsonvalue import Json
from yurecheck.trace.verdict import Finding


def mismatches(dt: Sequence[float], step: float, line: float) -> list[int]:
    return [frame for frame, value in enumerate(dt) if not abs(value - step) <= line]


def step_findings(dt: Sequence[float], dt_num: int, dt_den: int, line: float) -> list[Finding]:
    bad = mismatches(dt, dt_num / dt_den, line)
    if not bad:
        return []
    detail = (
        f"{len(bad)} フレームの dt が {dt_num}/{dt_den} 秒から {line} 秒より離れている"
        f"(最初はフレーム {bad[0]} の {dt[bad[0]]!r} 秒)"
    )
    return [Finding("dt-mismatch", "dt", detail)]


def ledger_findings(dt: Sequence[float], ticks: Sequence[Mapping[str, Json]]) -> list[Finding]:
    bad = [frame for frame, (value, row) in enumerate(zip(dt, ticks, strict=False)) if row.get("outer_dt") != value]
    if not bad:
        return []
    return [
        Finding(
            "tick-dt",
            f"tick.jsonl:{bad[0] + 1}",
            f"{len(bad)} 行の outer_dt が dt の配列と違う(最初はフレーム {bad[0]})",
        )
    ]
