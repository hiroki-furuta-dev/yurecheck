import functools
import json
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.engine import suite
from yurecheck.engine.job import Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import jsonvalue
from yurecheck.judge import promises, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Judgment, Outcome

RUN_IDS = Path(__file__).with_name("run_ids.json")
USAGE = "usage.tsv"
HEADLESS = ("-batchmode", "-nographics")
WINDOW = ("-screen-fullscreen", "0", "-screen-width", "640", "-screen-height", "360")
SOAK = 50
SETTLED = 10
TIME_LINE = "D.run_p95_s"
MEMORY_LINE = "D.memory_growth_bytes"


@dataclass(frozen=True)
class Round:
    name: str
    cases: tuple[Case, ...]
    flags: tuple[str, ...]
    render: str


@dataclass(frozen=True)
class Usage:
    name: str
    seconds: float
    managed: int
    native: int


def numbered(found: Sequence[Case]) -> tuple[Case, ...]:
    return tuple(replace(entry, name=f"{index:03d}-{entry.name}") for index, entry in enumerate(found))


def original(name: str) -> str:
    return name.partition("-")[2]


def rounds(soak: int = SOAK) -> tuple[Round, ...]:
    whole = suite.cases()
    known = {entry.name: entry for entry in whole}
    picked = [known[f"{tool}-{kind}"] for tool in suite.SPRUNG for kind in ("sway-0", "hang", "reset")]
    repeated = [known[f"{tool}-sway-0"] for _ in range(soak) for tool in suite.SPRUNG]
    return (
        Round("run", whole, HEADLESS, "none"),
        Round("reversed", numbered(picked[::-1]), HEADLESS, "none"),
        Round("offscreen", numbered(picked), ("-batchmode",), "offscreen"),
        Round("window", numbered(picked), WINDOW, "normal"),
        Round("soak", numbered(repeated), HEADLESS, "none"),
    )


def run_ids() -> dict[str, str]:
    return {entry.name: jsonvalue.text(entry.job.sections["run"], "run_id") for entry in suite.cases()}


def ids_text() -> str:
    return json.dumps(run_ids(), indent=2) + "\n"


def same_ids(path: Path = RUN_IDS) -> Judgment:
    name = "仕事の番号"
    recorded = jsonvalue.table(jsonvalue.parse(path.read_text(encoding="utf-8"))) or {}
    here = run_ids()
    changed = sorted(key for key in {*here, *recorded} if here.get(key) != recorded.get(key))
    if changed:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{len(changed)} 本の番号が、記録した番号と違う: {', '.join(changed)}。"
            "直し方: 機械によって丸めの変わる計算を、仕事を作るコードから除く",
        )
    return Judgment(name, Outcome.PASS, f"{len(here)} 本とも、別の機械で記録した番号と同じ")


def same_outputs(name: str, plain: Trace, other: Trace, render: str) -> str | None:
    blocked = promises.unobserved(name, [plain, other], promises.OUTPUTS)
    if blocked is not None:
        return blocked.detail
    shown = jsonvalue.text(jsonvalue.member(other.manifest.raw, "engine"), "render")
    if shown != render:
        return f"描画が {render} の実行のはずが、目録は {shown}"
    changed = promises.differing([plain, other])
    return f"{', '.join(changed)} が違う" if changed else None


def compared(name: str, found: Round, plain: suite.Read, read: suite.Read) -> Judgment:
    problems = [
        f"{entry.name}: {problem}"
        for entry in found.cases
        if (problem := same_outputs(name, plain(original(entry.name)), read(entry.name), found.render)) is not None
    ]
    if problems:
        return Judgment(
            name,
            Outcome.FAIL,
            f"{len(found.cases)} 本のうち {len(problems)} 本が、通常の束の結果と合わない({problems[0]})。"
            "直し方: 前の仕事の状態と、描画の有無で変わる処理が、軌跡に入っていないかを調べる",
        )
    return Judgment(name, Outcome.PASS, f"{len(found.cases)} 本とも、通常の束の結果とビット一致した")


def usage(path: Path) -> tuple[Usage, ...]:
    try:
        rows = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines()]
        return tuple(Usage(name, float(seconds), int(managed), int(native)) for name, seconds, managed, native in rows)
    except (OSError, ValueError) as error:
        raise Rejected(
            f"時間とメモリの記録を読めない: {path.name}。直し方: 受け口と Python の commit をそろえる"
        ) from error


def ranked(values: Sequence[float], share: float) -> float:
    return sorted(values)[math.ceil(share * len(values)) - 1]


def pace(tool: Tool, found: Sequence[Usage], lines: Thresholds) -> Judgment:
    name = f"{tool}: 賭けD 1実行の時間"
    seconds = [entry.seconds for entry in found]
    middle, high, line = ranked(seconds, 0.5), ranked(seconds, 0.95), lines.value(TIME_LINE)
    detail = f"{len(seconds)} 本の中央値 {middle:.3g} 秒、95 % 点 {high:.3g} 秒(線は {line:.3g} 秒)"
    if not high <= line:
        return Judgment(name, Outcome.FAIL, f"{detail}。直し方: 読み込み・計算・書き出しのどれが長いかを分けて測る")
    return Judgment(name, Outcome.PASS, detail)


def growth(kind: str, sizes: Sequence[int], lines: Thresholds) -> Judgment:
    name = f"賭けD メモリ({kind})"
    if len(sizes) <= SETTLED or min(sizes) <= 0:
        return Judgment(
            name, Outcome.NOT_OBSERVED, "メモリの量が記録に無い。直し方: Player で値の取れる関数に替えて流し直す"
        )
    each, line = (sizes[-1] - sizes[SETTLED]) / (len(sizes) - 1 - SETTLED), lines.value(MEMORY_LINE)
    detail = f"{SETTLED + 1} 本目から最後まで、1 本あたり {each:.3g} バイト増えた(線は {line:.3g} バイト)"
    if each > line:
        return Judgment(name, Outcome.FAIL, f"{detail}。直し方: 仕事の終わりに、素材と道具の確保を全部放す")
    return Judgment(name, Outcome.PASS, detail)


def soaked(found: Sequence[Usage], lines: Thresholds) -> list[Judgment]:
    return [
        *(pace(tool, [entry for entry in found if f"-{tool}-" in entry.name], lines) for tool in suite.SPRUNG),
        growth("C# の管理", [entry.managed for entry in found], lines),
        growth("Unity の確保", [entry.native for entry in found], lines),
    ]


def judge(directory: Path, planned: Sequence[Round], lines: Thresholds) -> list[Judgment]:
    found = {entry.name: entry for entry in planned}
    read: Mapping[str, suite.Read] = {
        name: suite.reader(directory / name, entry.cases, lines) for name, entry in found.items()
    }
    plain = functools.cache(read["run"])
    names = {
        "reversed": "P08 束の順",
        "offscreen": "P09 描画(画面なしの描画)",
        "window": "P09 描画(ウィンドウ)",
        "soak": "P08 束の順(連続)",
    }
    return [
        same_ids(),
        *suite.judge(directory / "run", found["run"].cases, lines),
        *(compared(title, found[name], plain, read[name]) for name, title in names.items()),
        *soaked(usage(directory / "soak" / USAGE), lines),
    ]


def main(arguments: Sequence[str]) -> int:
    if len(arguments) == 1 and arguments[0] == "ids":
        RUN_IDS.write_text(ids_text(), encoding="utf-8", newline="\n")
        return 0
    if len(arguments) != 2 or arguments[0] != "judge":
        sys.stderr.write("使い方: python -m yurecheck.engine.rounds ids | judge <結果のフォルダ>\n")
        return 2
    try:
        judged = judge(Path(arguments[1]), rounds(), thresholds.load())
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(suite.report(judged).encode("utf-8"))
    return 0 if all(entry.outcome is Outcome.PASS for entry in judged) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
