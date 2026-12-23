from dataclasses import replace

from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace import orientation, summary, timing
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Finding

DT_LINE = "P03.dt_abs_s"
PROBE_LINE = "P01.probe_volume_rel"
ROTATION_LINE = "P01.rotation_length_abs"


def timing_findings(trace: Trace, lines: Thresholds) -> list[Finding]:
    if "dt" not in trace.arrays:
        return []
    dt = arrays.numbers(trace.arrays["dt"])
    found = trace.manifest
    return [
        *timing.step_findings(dt, found.dt_num, found.dt_den, lines.value(DT_LINE)),
        *timing.ledger_findings(dt, trace.ticks),
    ]


def summary_findings(trace: Trace) -> list[Finding]:
    try:
        text = (trace.directory / summary.SUMMARY_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return [Finding("summary-malformed", summary.SUMMARY_FILE, "要約のファイルを読めない")]
    return summary.findings(text, trace.arrays, trace.ticks)


def rotation_findings(trace: Trace, lines: Thresholds) -> list[Finding]:
    if "bones/rot" not in trace.arrays:
        return []
    return orientation.rotation_findings(trace.arrays["bones/rot"], lines.value(ROTATION_LINE))


def examine(trace: Trace, lines: Thresholds, bones: Skeleton, asset_sha256: str | None = None) -> Trace:
    positions = trace.arrays.get("bones/pos")
    facing = orientation.findings(trace.manifest, positions, bones, lines.value(PROBE_LINE), asset_sha256)
    extra = (*timing_findings(trace, lines), *summary_findings(trace), *facing, *rotation_findings(trace, lines))
    return replace(trace, findings=(*trace.findings, *extra))
