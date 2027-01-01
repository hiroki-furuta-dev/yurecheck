import ast
import re
import sys
from collections.abc import Sequence
from pathlib import Path

RULES = Path("core/yurecheck/engine/job.py")
RULE = "problem"
READER = re.compile(r'\b(?:Format|FORMAT) = "yurecheck\.job/')
CUT_SHORT = "刻みが無い。"
FIX = (
    f"仕事の読み手に、{RULES.as_posix()} の {RULE} と同じ検査が無いか、拒む文言が違う。"
    f"直し方: {RULE} を読み、同じ条件と同じ文言の検査を読み手に足す"
)


def refusals(tree: ast.Module) -> list[str]:
    return [
        part.value
        for function in tree.body
        if isinstance(function, ast.FunctionDef) and function.name == RULE
        for node in ast.walk(function)
        if isinstance(node, ast.Return) and node.value is not None
        for part in ast.walk(node.value)
        if isinstance(part, ast.Constant) and isinstance(part.value, str) and not part.value.startswith(CUT_SHORT)
    ]


def main(names: Sequence[str]) -> int:
    wanted = refusals(ast.parse(RULES.read_text(encoding="utf-8")))
    wrong: list[str] = []
    for name in names:
        if not name.endswith((".cs", ".cpp")):
            continue
        source = Path(name).read_text(encoding="utf-8")
        if READER.search(source):
            wrong.extend(f"{name}: {wording}" for wording in wanted if wording not in source)
    if not wanted:
        wrong.append(f"{RULES.as_posix()}: {RULE} の文言が1つも見つからない")
    if not wrong:
        return 0
    sys.stdout.write("\n".join((*wrong, FIX)) + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
