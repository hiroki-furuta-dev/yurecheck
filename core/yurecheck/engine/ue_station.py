import argparse
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.engine import preflight, station, suite, ue_preflight, ue_suite
from yurecheck.engine.preflight import Machine, State
from yurecheck.engine.rounds import Round
from yurecheck.engine.station import Execute, Step
from yurecheck.engine.ue_preflight import Engine
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Outcome

LIBRARIES = (
    "yurecheck_refsolver.lib",
    "yurecheck_reference_tool.lib",
    "yurecheck_job.lib",
    "yurecheck_trace.lib",
    "yurecheck_coordinates.lib",
)
TARGETS = ("YurecheckHostEditor", "YurecheckHost")
QUIET = ("-unattended", "-nosplash", "-nosound", "-nopause")
DRAWING = {
    "none": ("-nullrhi",),
    "offscreen": ("-RenderOffscreen",),
    "normal": ("-windowed", "-ResX=640", "-ResY=360"),
}


@dataclass(frozen=True)
class UeLayout:
    root: Path

    @property
    def host(self) -> Path:
        return self.root / "engines" / "ue" / "host"

    @property
    def project(self) -> Path:
        return self.host / "YurecheckHost.uproject"

    @property
    def third_party(self) -> Path:
        return self.host / "Plugins" / "Yurecheck" / "Source" / "ThirdParty" / "YurecheckNative"

    @property
    def commit(self) -> Path:
        return self.host / "commit.txt"

    @property
    def work(self) -> Path:
        return self.root / "build" / "ue-station"

    @property
    def native(self) -> Path:
        return self.work / "native"

    @property
    def results(self) -> Path:
        return self.work / "results"

    def build_log(self, target: str) -> Path:
        return self.work / f"build-{target}.log"

    def game_log(self, name: str) -> Path:
        return self.work / f"game-{name}.log"


def named(toolset: str) -> str:
    family = "v143" if toolset.startswith(("14.3", "14.4")) else "v145"
    return f"{family},version={toolset}"


def native_steps(layout: UeLayout, cmake: str, ctest: str, toolset: str | None) -> tuple[Step, ...]:
    chosen = () if toolset is None else ("-T", named(toolset))
    return station.native_steps(layout.root, layout.native, cmake, ctest, (*chosen, "--fresh"))


def build_steps(layout: UeLayout, engine: Engine) -> tuple[Step, ...]:
    return tuple(
        Step(
            f"UE のビルド({target})",
            (
                str(engine.builder),
                target,
                "Win64",
                "Development",
                f"-Project={layout.project}",
                "-WaitMutex",
                f"-Log={layout.build_log(target)}",
            ),
            layout.build_log(target),
        )
        for target in TARGETS
    )


def flow_step(layout: UeLayout, engine: Engine, found: Round) -> Step:
    log = layout.game_log(found.name)
    return Step(
        f"仕事を流す({found.name})",
        (
            str(engine.editor),
            str(layout.project),
            "-game",
            *DRAWING[found.render],
            *QUIET,
            f"-abslog={log}",
            f"-yurecheck={layout.results / found.name}",
        ),
        log,
    )


def prepare(layout: UeLayout, commit: str, solver: Path | None = None) -> None:
    built, target = layout.native / "Release", layout.third_party
    for stale in (target / "include", target / "lib", layout.results):
        if stale.exists():
            shutil.rmtree(stale)
    shutil.copytree(layout.root / "native" / "include", target / "include")
    for name in (station.LIBRARY, *LIBRARIES):
        station.placed(built / name, target / "lib" / "Win64" / name)
    if solver is not None:
        station.placed(solver, target / "lib" / "Win64" / station.LIBRARY)
    layout.commit.write_text(f"{commit}\n", encoding="utf-8", newline="\n")
    ue_suite.prepare(layout.results)


def written(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)


def concluded(layout: UeLayout, unity: Path | None, lines: Thresholds) -> int:
    judged = ue_suite.judge(layout.results, lines)
    written(layout.results / "report.md", suite.report(judged))
    passed = all(entry.outcome is Outcome.PASS for entry in judged)
    if unity is None:
        return 0 if passed else 1
    compared = ue_suite.compare(unity, layout.results, lines)
    written(layout.results / "compare.md", compared.report)
    return 0 if passed and compared.passed else 1


def checked(layout: UeLayout, machine: Machine, unity: Path | None, solver: Path | None) -> Engine:
    if not layout.project.is_file():
        raise Rejected(
            f"UE の台のプロジェクトが無い: {layout.project.relative_to(layout.root).as_posix()}。"
            "直し方: UE の受け口(engines/ue/host)の入った commit に切り替えてから流す"
        )
    if unity is not None and not (unity / "run" / "results").is_dir():
        raise Rejected(
            "--unity-results のフォルダに run/results が無い。"
            "直し方: python -m yurecheck.engine.station を流し、build/station/results を渡す"
        )
    if solver is not None and not solver.is_file():
        raise Rejected("--solver の DLL が無い。直し方: Unity の実行に使った yurecheck_refsolver.dll のパスを渡す")
    items = ue_preflight.inspect(machine)
    engine = ue_preflight.engine(machine)
    if engine is None or any(item.state is State.MISSING for item in items):
        raise Rejected(f"要る道具が足りない。直し方: 表の「足りない」を入れる\n{preflight.report(items)}")
    return engine


def operate(
    layout: UeLayout,
    machine: Machine,
    execute: Execute,
    unity: Path | None = None,
    toolset: str | None = None,
    solver: Path | None = None,
) -> int:
    engine = checked(layout, machine, unity, solver)
    commit = station.committed(machine, layout.root)
    cmake, ctest = (preflight.cmake_tool(machine, name) or name for name in ("cmake", "ctest"))
    chosen = toolset or ue_preflight.recommended(machine)
    station.perform(native_steps(layout, cmake, ctest, chosen), execute)
    prepare(layout, commit, solver)
    station.perform(build_steps(layout, engine), execute)
    for found in ue_suite.batches():
        try:
            station.perform([flow_step(layout, engine, found)], execute)
        except Rejected as error:
            raise Rejected(f"{error}\n{station.failures(layout.results / found.name)}") from error
    return concluded(layout, unity, thresholds.load())


class Options(argparse.Namespace):
    unity_results: Path | None = None
    toolset: str | None = None
    solver: Path | None = None


def options(arguments: Sequence[str]) -> Options:
    parser = argparse.ArgumentParser(prog="python -m yurecheck.engine.ue_station")
    parser.add_argument("--unity-results", type=Path, help="Unity の station の結果のフォルダ。渡すと E0・E1 も比べる")
    parser.add_argument(
        "--toolset", help=f"MSVC のツールセットの版。省くと、{ue_preflight.TOOLSET} 系があればそれを使う"
    )
    parser.add_argument(
        "--solver", type=Path, help="参照の DLL。Unity の実行に使った物を渡すと、同じ DLL になり E1 を判定できる"
    )
    return parser.parse_args(arguments, namespace=Options())


def main(arguments: Sequence[str]) -> int:
    chosen = options(arguments)
    return station.guarded(
        lambda: operate(
            UeLayout(station.ROOT),
            preflight.this_machine(),
            station.execute,
            chosen.unity_results,
            chosen.toolset,
            chosen.solver,
        )
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
