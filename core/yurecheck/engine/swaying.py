import sys
from collections.abc import Sequence
from pathlib import Path

from yurecheck.engine import breakage, suite
from yurecheck.engine.job import Tool
from yurecheck.judge import breaking, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import swaying
from yurecheck.metrics.swaying import Sway
from yurecheck.synthetic import humanoid
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

CUT = "L3.flutter_cut_hz"
SPAN = "L3.flutter_span_s"


def sway(trace: Trace, lines: Thresholds) -> Sway:
    blocked = breaking.unready("揺れの値", [trace], breaking.NEEDED)
    if blocked is not None:
        raise Rejected(blocked.detail)
    return swaying.sway(trace, humanoid.SKELETON, breakage.PART, lines.value(CUT), lines.value(SPAN))


def measure(directory: Path, lines: Thresholds) -> dict[str, Sway]:
    cases = suite.cases()
    read = suite.reader(directory / "run", cases, lines)
    return {entry.name: sway(read(entry.name), lines) for entry in cases if entry.job.tool is not Tool.OFF}


def shown(value: float | None, length: float) -> str:
    return "短くて測れない" if value is None else f"{value * 1000.0:.3g} mm({value / length:.3g})"


def report(found: dict[str, Sway]) -> str:
    rows = [
        f"| {name} | {shown(entry.offset_m, entry.length_m)} | {shown(entry.swing_m, entry.length_m)} "
        f"| {shown(entry.flutter_m, entry.length_m)} |"
        for name, entry in found.items()
    ]
    head = ("| 実行 | 元の姿勢からのずれ | 揺れの大きさ | ばたつき |", "|---|---|---|---|")
    note = "かっこの中は、部位の長さで割った値。合否は付けていない。線は、人の良否を集めてから決める"
    return "\n".join((*head, *rows, "", note)) + "\n"


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 1:
        sys.stderr.write("使い方: python -m yurecheck.engine.swaying <結果のフォルダ>\n")
        return 2
    try:
        text = report(measure(Path(arguments[0]), thresholds.load()))
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
