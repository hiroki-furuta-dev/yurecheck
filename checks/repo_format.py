import sys
from collections.abc import Sequence
from pathlib import Path

from mechanized_agent_dev import tools
from mechanized_agent_dev.checks import python_lint

FIX = "リポジトリの設定と違う書式になっている。直し方: ruff format を直接呼ばず、uv run mad format で書式を直す"


def main(names: Sequence[str]) -> int:
    files = [name for name in names if name.endswith(".py")]
    if not files:
        return 0
    code, text = tools.output(Path.cwd(), "ruff", "format", "--check", *python_lint.config_args(), "--", *files)
    if code == 0:
        return 0
    sys.stdout.write(f"{text}{FIX}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
