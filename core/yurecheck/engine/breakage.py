import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from yurecheck.engine import rounds, suite
from yurecheck.engine.job import Tool
from yurecheck.judge import breaking, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics.breaking import Part
from yurecheck.synthetic import humanoid
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

PART = Part("chain", humanoid.CHAIN)
ORDERED = "sway-0"


def alone(trace: Trace, lines: Thresholds) -> list[Judgment]:
    bones = humanoid.SKELETON
    return [
        breaking.finite(trace),
        breaking.stretch(trace, bones, lines),
        breaking.swing(trace, bones, PART, lines),
        breaking.speed(trace, bones, PART, lines),
    ]


def named(label: str, found: Sequence[Judgment]) -> list[Judgment]:
    return [replace(entry, name=f"{label}: {entry.name}") for entry in found]


def judge(directory: Path, lines: Thresholds) -> list[Judgment]:
    planned = {entry.name: entry for entry in rounds.rounds()}
    read = suite.reader(directory / "run", planned["run"].cases, lines)
    turned = suite.reader(directory / "reversed", planned["reversed"].cases, lines)
    places = {rounds.original(entry.name): entry.name for entry in planned["reversed"].cases}
    found = [
        judgment
        for entry in planned["run"].cases
        if entry.job.tool is not Tool.OFF
        for judgment in named(entry.name, alone(read(entry.name), lines))
    ]
    for tool in suite.SPRUNG:
        name = f"{tool}-{ORDERED}"
        repeats = [read(f"{tool}-sway-{index}") for index in range(suite.REPEATS)]
        both = (breaking.repeated(repeats, lines), breaking.carried(read(name), turned(places[name]), lines))
        found.extend(named(tool, both))
    return found


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 1:
        sys.stderr.write("使い方: python -m yurecheck.engine.breakage <結果のフォルダ>\n")
        return 2
    try:
        found = judge(Path(arguments[0]), thresholds.load())
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    whole = breaking.layer(found)
    sys.stdout.buffer.write(f"{suite.report(found)}層① 壊れる: {whole.value}\n".encode())
    return 0 if whole is Outcome.PASS else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
