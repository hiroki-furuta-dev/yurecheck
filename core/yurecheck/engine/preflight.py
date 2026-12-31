import json
import os
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

UNITY = "6000.3.18f1"
DOTNET_MAJOR = 8
FREE_GB = 30
GIGA = 10**9
TIMEOUT_S = 60
VERSION = re.compile(r"\d+(?:\.\d+)+")
UNITY_VERSION = re.compile(r"\d+\.\d+\.\d+[abfp]\d+")
VSWHERE = "Microsoft Visual Studio/Installer/vswhere.exe"
VSWHERE_QUERY = (
    "-latest",
    "-products",
    "*",
    "-requires",
    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
)
CMAKE = "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin"
MONO_PLAYER = "Editor/Data/PlaybackEngines/windowsstandalonesupport/Variations/win64_player_nondevelopment_mono"

type Run = Callable[[Sequence[str]], str | None]


class State(StrEnum):
    PRESENT = "ある"
    MISSING = "足りない"
    UNKNOWN = "分からない"


@dataclass(frozen=True)
class Item:
    name: str
    state: State
    detail: str


@dataclass(frozen=True)
class Machine:
    system: str
    release: str
    environ: Mapping[str, str]
    free_bytes: int
    run: Run


def folder(machine: Machine, variable: str) -> Path | None:
    value = machine.environ.get(variable)
    return Path(value) if value else None


def first_version(text: str | None) -> str | None:
    found = VERSION.search(text or "")
    return found.group() if found else None


def windows(machine: Machine) -> Item:
    if machine.system != "Windows":
        return Item("Windows", State.MISSING, "Windows の PC で流す")
    return Item("Windows", State.PRESENT, first_version(machine.release) or "版は読めない")


def command(machine: Machine, name: str, how: str) -> Item:
    found = first_version(machine.run((name, "--version")))
    return Item(name, State.PRESENT, found) if found else Item(name, State.MISSING, how)


def dotnet(machine: Machine) -> Item:
    name = f".NET SDK {DOTNET_MAJOR} 以降"
    text = machine.run(("dotnet", "--list-sdks")) or ""
    found = [version for line in text.splitlines() if (version := first_version(line.split(" ")[0]))]
    if any(int(version.split(".")[0]) >= DOTNET_MAJOR for version in found):
        return Item(name, State.PRESENT, ", ".join(found))
    return Item(name, State.MISSING, f"ある版: {', '.join(found) or 'なし'}。.NET SDK {DOTNET_MAJOR} を入れる")


def vswhere(machine: Machine, wanted: str) -> str | None:
    home = folder(machine, "ProgramFiles(x86)")
    if home is None or not (home / VSWHERE).is_file():
        return None
    return machine.run((str(home / VSWHERE), *VSWHERE_QUERY, "-utf8", "-property", wanted))


def vs_install(machine: Machine) -> Path | None:
    lines = (vswhere(machine, "installationPath") or "").split("\n")
    place = lines[0].strip()
    return Path(place) if place else None


def cmake_tool(machine: Machine, name: str) -> str | None:
    if machine.run((name, "--version")) is not None:
        return name
    home = vs_install(machine)
    bundled = None if home is None else home / CMAKE / f"{name}.exe"
    return str(bundled) if bundled is not None and bundled.is_file() else None


def compiler(machine: Machine) -> Item:
    name = "C++ のコンパイラ(MSVC)"
    how = "Visual Studio か Build Tools の「C++ によるデスクトップ開発」を入れる"
    found = first_version(vswhere(machine, "installationVersion"))
    return Item(name, State.PRESENT, found) if found else Item(name, State.MISSING, how)


def chosen_folder(machine: Machine) -> Path | None:
    home = folder(machine, "APPDATA")
    if home is None:
        return None
    try:
        found: object = json.loads((home / "UnityHub" / "secondaryInstallPath.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return Path(found) if isinstance(found, str) and found else None


def editors(machine: Machine) -> Mapping[str, Path]:
    program = folder(machine, "ProgramFiles")
    places = (None if program is None else program / "Unity" / "Hub" / "Editor", chosen_folder(machine))
    return {
        home.name: home
        for place in places
        if place is not None and place.is_dir()
        for home in sorted(place.iterdir())
        if UNITY_VERSION.fullmatch(home.name) and (home / "Editor" / "Unity.exe").is_file()
    }


def unity(machine: Machine) -> Item:
    name = f"Unity {UNITY}"
    found = editors(machine)
    if UNITY not in found:
        others = ", ".join(sorted(found)) or "なし"
        return Item(name, State.MISSING, f"ある版: {others}。Unity Hub で {UNITY} を入れる")
    if not (found[UNITY] / MONO_PLAYER).is_dir():
        return Item(name, State.UNKNOWN, "エディタはある。Windows の Player の部品(Mono)が決まった場所に無い")
    return Item(name, State.PRESENT, "エディタと Windows の Player の部品(Mono)")


def license_file(machine: Machine) -> Item:
    name = "Unity のライセンス"
    shared, own = folder(machine, "ProgramData"), folder(machine, "LOCALAPPDATA")
    legacy = shared is not None and (shared / "Unity" / "Unity_lic.ulf").is_file()
    entitled = own is not None and any((own / "Unity" / "licenses").glob("*.xml"))
    if legacy or entitled:
        return Item(
            name, State.UNKNOWN, "ファイルはあるが、期限は見ていない。Unity Hub で期限が切れていないかを確かめる"
        )
    return Item(name, State.UNKNOWN, "ファイルが決まった場所に無い。Unity Hub にサインインして有効化を確かめる")


def space(machine: Machine) -> Item:
    name = f"空き容量 {FREE_GB} GB 以上"
    free = machine.free_bytes // GIGA
    return Item(name, State.PRESENT if free >= FREE_GB else State.MISSING, f"{free} GB")


def inspect(machine: Machine) -> tuple[Item, ...]:
    return (
        windows(machine),
        command(machine, "git", "Git for Windows を入れる"),
        command(machine, "uv", "uv を入れる"),
        dotnet(machine),
        compiler(machine),
        unity(machine),
        license_file(machine),
        space(machine),
    )


def report(items: Sequence[Item]) -> str:
    rows = [f"| {item.name} | {item.state} | {item.detail} |" for item in items]
    missing = [item.name for item in items if item.state is State.MISSING]
    verdict = f"足りない物: {'、'.join(missing)}" if missing else "足りない物は無い"
    return "\n".join(("| 物 | 状態 | 詳しく |", "|---|---|---|", *rows, "", verdict)) + "\n"


def output(arguments: Sequence[str]) -> str | None:
    tool = shutil.which(arguments[0])
    if tool is None:
        return None
    try:
        done = subprocess.run((tool, *arguments[1:]), capture_output=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def this_machine() -> Machine:
    return Machine(platform.system(), platform.version(), os.environ, shutil.disk_usage(Path.cwd()).free, output)


def main() -> int:
    items = inspect(this_machine())
    sys.stdout.buffer.write(report(items).encode("utf-8"))
    return 1 if any(item.state is State.MISSING for item in items) else 0


if __name__ == "__main__":
    sys.exit(main())
