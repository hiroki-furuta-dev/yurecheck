import ast
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

LAUNCHERS = frozenset({"run", "Popen", "call", "check_call", "check_output"})
PACKAGE = "yurecheck"
FIX = (
    "sys.executable を env なしで起動していて、子プロセスが、検査の写しや PR の側でなく、入れてある元のコードを読む。"
    '直し方: env={**os.environ, "PYTHONPATH": str(Path(<試すモジュール>.__file__).parents[<core までの段の数>])} を渡す。'
    "リポジトリのコードを読まない1ファイルの台本なら、-I を付けて起動する"
)

type Bindings = Mapping[str, Sequence[ast.expr]]


def launchers(tree: ast.Module) -> frozenset[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.asname or alias.name for alias in node.names if alias.name == "subprocess"]
            found.update(f"{module}.{name}" for module in modules for name in LAUNCHERS)
        elif isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            found.update(alias.asname or alias.name for alias in node.names if alias.name in LAUNCHERS)
    return frozenset(found)


def interpreters(tree: ast.Module) -> frozenset[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(f"{alias.asname or alias.name}.executable" for alias in node.names if alias.name == "sys")
        elif isinstance(node, ast.ImportFrom) and node.module == "sys":
            found.update(alias.asname or alias.name for alias in node.names if alias.name == "executable")
    return frozenset(found)


def within(scope: ast.AST) -> Iterator[ast.AST]:
    for child in ast.iter_child_nodes(scope):
        yield child
        if not isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            yield from within(child)


def bound(scope: ast.AST) -> dict[str, list[ast.expr]]:
    found: dict[str, list[ast.expr]] = {}
    for node in within(scope):
        targets = (
            node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        )
        value = node.value if isinstance(node, ast.Assign | ast.AnnAssign) else None
        for target in targets:
            if isinstance(target, ast.Name) and value is not None:
                found.setdefault(target.id, []).append(value)
    return found


def reached(node: ast.expr, names: Bindings, seen: frozenset[str]) -> Iterator[ast.expr]:
    for inner in ast.walk(node):
        if isinstance(inner, ast.expr):
            yield inner
        if isinstance(inner, ast.Name) and inner.id not in seen:
            for value in names.get(inner.id, ()):
                yield from reached(value, names, seen | {inner.id})


def command(call: ast.Call) -> ast.expr | None:
    if call.args:
        return call.args[0]
    return next((keyword.value for keyword in call.keywords if keyword.arg == "args"), None)


def given_env(call: ast.Call) -> bool:
    return any(
        keyword.arg is None
        or (keyword.arg == "env" and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is None))
        for keyword in call.keywords
    )


def isolated(parts: Sequence[ast.expr]) -> bool:
    texts = [part.value for part in parts if isinstance(part, ast.Constant) and isinstance(part.value, str)]
    return "-I" in texts and not any(PACKAGE in text for text in texts)


def bare(scope: ast.AST, outer: Bindings, starts: frozenset[str], pythons: frozenset[str]) -> Iterator[int]:
    names = {**outer, **bound(scope)}
    for node in within(scope):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield from bare(node, names, starts, pythons)
        if not isinstance(node, ast.Call) or ast.unparse(node.func) not in starts or given_env(node):
            continue
        asked = command(node)
        parts = [] if asked is None else list(reached(asked, names, frozenset()))
        if any(ast.unparse(part) in pythons for part in parts) and not isolated(parts):
            yield node.lineno


def main(names: Sequence[str]) -> int:
    wrong: list[str] = []
    for name in names:
        if name.endswith(".py"):
            tree = ast.parse(Path(name).read_text(encoding="utf-8"))
            lines = sorted(bare(tree, {}, launchers(tree), interpreters(tree)))
            wrong.extend(f"{name}:{line}: env なしで sys.executable を起動している" for line in lines)
    if not wrong:
        return 0
    sys.stdout.write("\n".join((*wrong, FIX)) + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
