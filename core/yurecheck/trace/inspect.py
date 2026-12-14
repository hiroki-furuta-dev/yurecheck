from dataclasses import replace

from yurecheck.ext import arrays
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace import timing
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Finding

DT_LINE = "P03.dt_abs_s"


def timing_findings(trace: Trace, lines: Thresholds) -> list[Finding]:
    if "dt" not in trace.arrays:
        return []
    dt = arrays.numbers(trace.arrays["dt"])
    found = trace.manifest
    return [
        *timing.step_findings(dt, found.dt_num, found.dt_den, lines.value(DT_LINE)),
        *timing.ledger_findings(dt, trace.ticks),
    ]


def examine(trace: Trace, lines: Thresholds) -> Trace:
    return replace(trace, findings=(*trace.findings, *timing_findings(trace, lines)))
