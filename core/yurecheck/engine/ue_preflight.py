import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.engine import preflight
from yurecheck.engine.preflight import Item, Machine, State

UNREAL = "5.8"
TOOLSET = "14.44"
EDITOR = "Engine/Binaries/Win64/UnrealEditor-Cmd.exe"
BUILDER = "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.exe"
STAMP = "Engine/Build/Build.version"


@dataclass(frozen=True)
class Engine:
    root: Path
    version: str | None

    @property
    def editor(self) -> Path:
        return self.root / EDITOR

    @property
    def builder(self) -> Path:
        return self.root / BUILDER


def stamped(root: Path) -> str | None:
    try:
        found: object = json.loads((root / STAMP).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    match found:
        case {"MajorVersion": int(major), "MinorVersion": int(minor), "PatchVersion": int(patch)}:
            return f"{major}.{minor}.{patch}"
        case _:
            return None


def places(machine: Machine) -> Mapping[str, Path]:
    program = preflight.folder(machine, "ProgramFiles")
    found = {
        "UE_ROOT": preflight.folder(machine, "UE_ROOT"),
        "既定の場所": None if program is None else program / "Epic Games" / f"UE_{UNREAL}",
    }
    return {name: root for name, root in found.items() if root is not None}


def fits(engine: Engine) -> bool:
    known = engine.version is None or engine.version.startswith(f"{UNREAL}.")
    return known and engine.editor.is_file() and engine.builder.is_file()


def engine(machine: Machine) -> Engine | None:
    found = (Engine(root, stamped(root)) for root in places(machine).values())
    return next(filter(fits, found), None)


def lacking(root: Path) -> str:
    absent = [Path(part).name for part in (EDITOR, BUILDER) if not (root / part).is_file()]
    return f"{'、'.join(absent)} が無い" if absent else f"版が {stamped(root)}"


def unreal(machine: Machine) -> Item:
    name = f"Unreal Engine {UNREAL}"
    found = engine(machine)
    if found is None:
        seen = "、".join(f"{place}: {lacking(root)}" for place, root in places(machine).items())
        how = f"Epic Games Launcher で {UNREAL} を入れるか、UE_ROOT に UE のフォルダを書く"
        return Item(name, State.MISSING, f"{seen}。{how}" if seen else how)
    if found.version is None:
        return Item(name, State.UNKNOWN, "エディタと UnrealBuildTool はある。版の記録(Build.version)を読めない")
    return Item(name, State.PRESENT, f"{found.version}。エディタと UnrealBuildTool")


def bundled(machine: Machine, name: str) -> Item:
    tool = preflight.cmake_tool(machine, name)
    how = "Visual Studio の「Windows 用 C++ CMake ツール」を入れるか、CMake を PATH に入れる"
    found = None if tool is None else preflight.first_version(machine.run((tool, "--version")))
    if found is None:
        return Item(name, State.MISSING, how)
    return Item(name, State.PRESENT, found if tool == name else f"{found}(Visual Studio に同梱)")


def toolsets(machine: Machine) -> tuple[str, ...]:
    home = preflight.vs_install(machine)
    place = None if home is None else home / "VC" / "Tools" / "MSVC"
    if place is None or not place.is_dir():
        return ()
    return tuple(sorted(found.name for found in place.iterdir() if preflight.VERSION.fullmatch(found.name)))


def recommended(machine: Machine) -> str | None:
    return TOOLSET if any(found.startswith(f"{TOOLSET}.") for found in toolsets(machine)) else None


def compiler(machine: Machine) -> Item:
    found = preflight.compiler(machine)
    if found.state is State.MISSING:
        return found
    seen = f"{found.detail}。ツールセット: {', '.join(toolsets(machine)) or '読めない'}"
    if recommended(machine) is None:
        seen += f"。UE {UNREAL} の推奨の {TOOLSET} 系が見つからない。Visual Studio Installer の「個別のコンポーネント」で足せる"
    return replace(found, detail=seen)


def inspect(machine: Machine) -> tuple[Item, ...]:
    return (
        preflight.windows(machine),
        preflight.command(machine, "git", "Git for Windows を入れる"),
        preflight.command(machine, "uv", "uv を入れる"),
        bundled(machine, "cmake"),
        bundled(machine, "ctest"),
        compiler(machine),
        unreal(machine),
        preflight.space(machine),
    )


def main() -> int:
    items = inspect(preflight.this_machine())
    sys.stdout.buffer.write(preflight.report(items).encode("utf-8"))
    return 1 if any(item.state is State.MISSING for item in items) else 0


if __name__ == "__main__":
    sys.exit(main())
