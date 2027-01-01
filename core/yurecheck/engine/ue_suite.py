import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.engine import rounds, suite
from yurecheck.engine.job import Tool
from yurecheck.engine.rounds import Round
from yurecheck.engine.suite import Case
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import crossing, deform, promises, receiver, thresholds
from yurecheck.judge.crossing import Gaps
from yurecheck.judge.thresholds import Thresholds
from yurecheck.synthetic import dress, header, humanoid
from yurecheck.synthetic.header import Engine
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

UNITY: Engine = "unity"
UNREAL: Engine = "unreal"
RECEIVER = "yurecheck-unreal"
TOOLS = (Tool.OFF, Tool.REFERENCE)
OWN = ("engine", "measurement", "coordinates")
DEFORM = f"{Tool.REFERENCE}-deform"
AGAIN = tuple(f"{Tool.REFERENCE}-{kind}" for kind in ("sway-0", "hang", "reset"))
COMPARED = (Outcome.PASS, Outcome.FAIL)
USAGE = (
    "使い方: python -m yurecheck.engine.ue_suite write|judge <UE のフォルダ> [道具]"
    " | compare <Unity のフォルダ> <UE のフォルダ>\n"
)


@dataclass(frozen=True)
class Check:
    judgment: Judgment
    position_m: float | None = None
    rotation_deg: float | None = None


@dataclass(frozen=True)
class Pair:
    name: str
    inputs: Check
    outputs: Check


@dataclass(frozen=True)
class Comparison:
    pairs: tuple[Pair, ...]

    @property
    def passed(self) -> bool:
        return all(
            any(check.judgment.outcome is Outcome.PASS for check in side)
            and all(check.judgment.outcome in (Outcome.PASS, Outcome.NOT_APPLICABLE) for check in side)
            for side in ([pair.inputs for pair in self.pairs], [pair.outputs for pair in self.pairs])
        )

    @property
    def report(self) -> str:
        inputs, outputs = [pair.inputs for pair in self.pairs], [pair.outputs for pair in self.pairs]
        rows = [f"| {pair.name} | {' | '.join((*cells(pair.inputs), *cells(pair.outputs)))} |" for pair in self.pairs]
        reasons = [
            f"- {pair.name}: {check.judgment.name}: {check.judgment.outcome.value}。{check.judgment.detail}"
            for pair in self.pairs
            for check in (pair.inputs, pair.outputs)
            if check.judgment.outcome is not Outcome.PASS
        ]
        head = (
            "| 組 | E0 入力 | 位置の差(mm) | 向きの差(度) | E1 参照 | 位置の差(mm) | 向きの差(度) |",
            "|---|---|---|---|---|---|---|",
        )
        whole = f"| 全体の最大 | {' | '.join((*summed(inputs), *summed(outputs)))} |"
        final = f"両エンジンの比較: {'合格' if self.passed else '合格でない'}"
        return "\n".join((*head, *rows, whole, "", *reasons, *([""] if reasons else []), final)) + "\n"


def shown(value: float | None) -> str:
    return "—" if value is None else f"{value:.3g}"


def millimeters(value: float | None) -> float | None:
    return None if value is None else value * 1000.0


def cells(check: Check) -> tuple[str, str, str]:
    return (check.judgment.outcome.value, shown(millimeters(check.position_m)), shown(check.rotation_deg))


def summed(checks: Sequence[Check]) -> tuple[str, str, str]:
    judged = [check for check in checks if check.judgment.outcome is not Outcome.NOT_APPLICABLE]
    passed = sum(check.judgment.outcome is Outcome.PASS for check in judged)
    far = max((check.position_m for check in checks if check.position_m is not None), default=None)
    turned = max((check.rotation_deg for check in checks if check.rotation_deg is not None), default=None)
    return (f"合格 {passed} / {len(judged)}", shown(millimeters(far)), shown(turned))


def rehosted(entry: Case) -> Case:
    whole = header.header(UNREAL, len(entry.job.ticks), entry.job.dt_den)
    changed: dict[str, dict[str, Json]] = {
        name: {
            key: value
            for key, value in jsonvalue.member(whole, name).items()
            if key not in suite.RECEIVED.get(name, ())
        }
        for name in OWN
    }
    moved = replace(entry.job, sections={**entry.job.sections, **changed, "receiver": {"name": RECEIVER}})
    run: dict[str, Json] = {**moved.sections["run"], "run_id": suite.run_id(moved)}
    return replace(entry, job=replace(moved, sections={**moved.sections, "run": run}))


def shared() -> tuple[Case, ...]:
    return tuple(entry for entry in suite.cases() if entry.job.tool in TOOLS)


def jobs() -> tuple[Case, ...]:
    return tuple(map(rehosted, (*shared(), suite.deforming(Tool.REFERENCE))))


def tool_jobs(tool: Tool) -> tuple[Case, ...]:
    return tuple(map(rehosted, suite.tool_jobs(tool, UNREAL)))


def judge_tool(directory: Path, tool: Tool, lines: Thresholds) -> list[Judgment]:
    return suite.judged_tool(tool, suite.reader(directory, tool_jobs(tool), lines), lines)


def batches() -> tuple[Round, ...]:
    whole = jobs()
    known = {entry.name: entry for entry in whole}
    picked = [known[name] for name in AGAIN]
    return (
        Round("run", whole, (), "none"),
        Round("reversed", rounds.numbered(picked[::-1]), (), "none"),
        Round("offscreen", rounds.numbered(picked), (), "offscreen"),
        Round("window", rounds.numbered(picked), (), "normal"),
    )


def prepare(directory: Path) -> tuple[Round, ...]:
    planned = batches()
    for entry in planned:
        suite.write(directory / entry.name, entry.cases)
    return planned


def judge(directory: Path, lines: Thresholds) -> list[Judgment]:
    planned = {entry.name: entry for entry in batches()}
    read = {name: suite.reader(directory / name, entry.cases, lines) for name, entry in planned.items()}
    plain = read["run"]
    loaded, bent = plain("loaded"), plain(DEFORM)
    titles = {
        "reversed": "P08 束の順",
        "offscreen": "P09 描画(画面なしの描画)",
        "window": "P09 描画(ウィンドウ)",
    }
    return [
        receiver.facing(loaded, humanoid.SKELETON, lines),
        receiver.unit(loaded, humanoid.RULER, 1.0, lines),
        promises.rigid_follow(plain("off-sway"), lines),
        *suite.judged_tool(Tool.REFERENCE, plain, lines),
        deform.deform(bent, "body", dress.BODY, humanoid.SKELETON, lines),
        deform.deform(bent, "spring", dress.SPRING, humanoid.SKELETON, lines),
        *(rounds.compared(title, planned[name], plain, read[name]) for name, title in titles.items()),
    ]


def checked(judgment: Judgment, gaps: Gaps | None) -> Check:
    return Check(judgment) if gaps is None else Check(judgment, gaps.position[0], gaps.rotation[0])


def paired(name: str, unity: Trace, unreal: Trace, lines: Thresholds) -> Pair:
    given = crossing.input_agreement(unity, unreal, lines)
    inputs = checked(given, crossing.input_gaps(unity, unreal) if given.outcome in COMPARED else None)
    if not (unity.manifest.tool_enabled or unreal.manifest.tool_enabled):
        skipped = Judgment(crossing.E1_NAME, Outcome.NOT_APPLICABLE, "両側とも道具を切った実行")
        return Pair(name, inputs, Check(skipped))
    found = crossing.reference_agreement(unity, unreal, lines)
    return Pair(
        name, inputs, checked(found, crossing.output_gaps(unity, unreal) if found.outcome in COMPARED else None)
    )


def compare_engines(unity: Mapping[str, Trace], unreal: Mapping[str, Trace], lines: Thresholds) -> Comparison:
    alone = sorted(set(unity) ^ set(unreal))
    if alone or not unity:
        raise Rejected(
            f"両エンジンの軌跡が対にならない(片側だけの実行: {', '.join(alone) or '無し。軌跡が1本も無い'})。"
            "直し方: 同じ名前の仕事を両エンジンで流し、両側の軌跡をそろえて渡す"
        )
    for wanted, traces in ((UNITY, unity), (UNREAL, unreal)):
        for name, trace in traces.items():
            if trace.manifest.engine_name != wanted:
                raise Rejected(
                    f"{wanted} の側の {name} が、{trace.manifest.engine_name} の軌跡になっている。"
                    "直し方: Unity の軌跡と UE の軌跡を、決まった順で渡す"
                )
    return Comparison(tuple(paired(name, trace, unreal[name], lines) for name, trace in unity.items()))


def compare(unity: Path, unreal: Path, lines: Thresholds) -> Comparison:
    ours, theirs = shared(), tuple(map(rehosted, shared()))
    first, second = suite.reader(unity / "run", ours, lines), suite.reader(unreal / "run", theirs, lines)
    names = [entry.name for entry in ours]
    return compare_engines({name: first(name) for name in names}, {name: second(name) for name in names}, lines)


def verdict(judged: Sequence[Judgment]) -> tuple[str, bool]:
    return suite.report(judged), all(entry.outcome is Outcome.PASS for entry in judged)


def main(arguments: Sequence[str]) -> int:
    lines = thresholds.load()
    try:
        match arguments:
            case ["write", directory]:
                prepare(Path(directory))
                return 0
            case ["write", directory, word]:
                suite.write(Path(directory), tool_jobs(suite.named(word)))
                return 0
            case ["judge", directory]:
                text, passed = verdict(judge(Path(directory), lines))
            case ["judge", directory, word]:
                text, passed = verdict(judge_tool(Path(directory), suite.named(word), lines))
            case ["compare", directory, other]:
                compared = compare(Path(directory), Path(other), lines)
                text, passed = compared.report, compared.passed
            case _:
                sys.stderr.write(USAGE)
                return 2
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
