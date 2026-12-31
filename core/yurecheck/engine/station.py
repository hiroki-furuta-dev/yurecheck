import io
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.engine import preflight, rounds, suite
from yurecheck.engine.preflight import Machine, State
from yurecheck.engine.rounds import HEADLESS, Round
from yurecheck.judge import thresholds
from yurecheck.trace import manifest
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Judgment, Outcome

ROOT = manifest.SCHEMAS.parent
LIBRARY = "yurecheck_refsolver.dll"
MANAGED = "Yurecheck.Trace.dll"
BUILD_METHOD = "Yurecheck.Unity.Builder.Build"
LIMIT_S = 5400
TAIL = 40

type Execute = Callable[[Sequence[str]], int]


@dataclass(frozen=True)
class Layout:
    root: Path

    @property
    def host(self) -> Path:
        return self.root / "engines" / "unity" / "host"

    @property
    def work(self) -> Path:
        return self.root / "build" / "station"

    @property
    def results(self) -> Path:
        return self.work / "results"

    @property
    def player(self) -> Path:
        return self.work / "player" / "yurecheck.exe"

    @property
    def editor_log(self) -> Path:
        return self.work / "editor.log"

    def player_log(self, name: str) -> Path:
        return self.work / f"player-{name}.log"


@dataclass(frozen=True)
class Step:
    name: str
    command: tuple[str, ...]
    log: Path | None = None


def native_steps(root: Path, target: Path, cmake: str, ctest: str, options: Sequence[str] = ()) -> tuple[Step, ...]:
    native = str(target)
    return (
        Step("DLL のビルドの用意", (cmake, "-S", str(root / "native"), "-B", native, "-A", "x64", *options)),
        Step("DLL のビルド", (cmake, "--build", native, "--config", "Release")),
        Step("DLL の試験ベクトルとの照合", (ctest, "--test-dir", native, "-C", "Release", "--output-on-failure")),
    )


def library_steps(layout: Layout, cmake: str = "cmake", ctest: str = "ctest") -> tuple[Step, ...]:
    return (
        *native_steps(layout.root, layout.work / "native", cmake, ctest),
        Step(
            "Yurecheck.Trace のビルド",
            (
                "dotnet",
                "build",
                str(layout.root / "dotnet" / "Yurecheck.Trace"),
                "-c",
                "Release",
                "-o",
                str(layout.work / "trace"),
            ),
        ),
    )


def build_step(layout: Layout, editor: Path) -> Step:
    return Step(
        "Unity の Player のビルド",
        (
            str(editor),
            *HEADLESS,
            "-projectPath",
            str(layout.host),
            "-executeMethod",
            BUILD_METHOD,
            "-yurecheckPlayer",
            str(layout.player),
            "-logFile",
            str(layout.editor_log),
        ),
        layout.editor_log,
    )


def flow_step(layout: Layout, found: Round) -> Step:
    log = layout.player_log(found.name)
    target = str(layout.results / found.name)
    return Step(
        f"仕事を流す({found.name})",
        (str(layout.player), *found.flags, "-yurecheck", target, "-logFile", str(log)),
        log,
    )


def placed(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def prepare(layout: Layout, commit: str) -> None:
    assets = layout.host / "Assets"
    placed(layout.work / "native" / "Release" / LIBRARY, assets / "Plugins" / "x86_64" / LIBRARY)
    placed(layout.work / "trace" / MANAGED, assets / "Plugins" / MANAGED)
    (assets / "Resources").mkdir(parents=True, exist_ok=True)
    for path, text in (
        (assets / "StreamingAssets" / "commit.txt", f"{commit}\n"),
        (layout.host / "ProjectSettings" / "ProjectVersion.txt", f"m_EditorVersion: {preflight.UNITY}\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    if layout.results.exists():
        shutil.rmtree(layout.results)
    for found in rounds.rounds():
        suite.write(layout.results / found.name, found.cases)


def committed(machine: Machine, root: Path) -> str:
    git = ("git", "-C", str(root))
    changed = machine.run((*git, "status", "--porcelain"))
    commit = (machine.run((*git, "rev-parse", "HEAD")) or "").strip()
    if changed is None or not commit:
        raise Rejected("git の状態を読めない。直し方: git で複製したフォルダの中で流す")
    if changed.strip():
        raise Rejected(
            "commit していない変更がある。直し方: 変更を commit してから流す(軌跡に、受け口の commit を書くため)"
        )
    return commit


def tail(step: Step) -> str:
    if step.log is None or not step.log.is_file():
        return ""
    lines = step.log.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(("", f"ログの最後の {min(TAIL, len(lines))} 行({step.log.name}):", *lines[-TAIL:]))


def perform(steps: Sequence[Step], execute: Execute) -> None:
    for step in steps:
        sys.stdout.write(f"== {step.name}\n")
        code = execute(step.command)
        if code != 0:
            raise Rejected(f"「{step.name}」が終了コード {code} で失敗した。直し方: 上の出力を読んで直す{tail(step)}")


def failures(directory: Path) -> str:
    path = directory / "failures.txt"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def operate(layout: Layout, machine: Machine, execute: Execute) -> int:
    items = preflight.inspect(machine)
    if any(item.state is State.MISSING for item in items):
        raise Rejected(f"要る道具が足りない。直し方: 表の「足りない」を入れる\n{preflight.report(items)}")
    commit = committed(machine, layout.root)
    sys.stdout.write(f"== 仕事の番号の照合\n{rounds.same_ids().detail}\n")
    cmake, ctest = (preflight.cmake_tool(machine, name) or name for name in ("cmake", "ctest"))
    perform(library_steps(layout, cmake, ctest), execute)
    prepare(layout, commit)
    editor = preflight.editors(machine)[preflight.UNITY] / "Editor" / "Unity.exe"
    perform([build_step(layout, editor)], execute)
    for found in rounds.rounds():
        try:
            perform([flow_step(layout, found)], execute)
        except Rejected as error:
            raise Rejected(f"{error}\n{failures(layout.results / found.name)}") from error
    return concluded(layout, rounds.judge(layout.results, rounds.rounds(), thresholds.load()))


def concluded(layout: Layout, judged: Sequence[Judgment]) -> int:
    text = suite.report(judged)
    (layout.results / "report.md").write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    return 0 if all(entry.outcome is Outcome.PASS for entry in judged) else 1


def execute(command: Sequence[str]) -> int:
    tool = shutil.which(command[0])
    if tool is None:
        return 127
    return subprocess.run((tool, *command[1:]), timeout=LIMIT_S, check=False).returncode


def guarded(work: Callable[[], int]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", line_buffering=True)
    try:
        return work()
    except (Rejected, subprocess.TimeoutExpired) as error:
        sys.stderr.write(f"{error}\n")
        return 1


def main() -> int:
    return guarded(lambda: operate(Layout(ROOT), preflight.this_machine(), execute))


if __name__ == "__main__":
    sys.exit(main())
