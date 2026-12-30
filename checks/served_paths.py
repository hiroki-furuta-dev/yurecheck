import ast
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

SERVER = Path("core/yurecheck/rating/serve.py")
PACKAGE = "yurecheck.rating"
MODULE = f"{PACKAGE}.serve"
UNKNOWN = "0"
LOCAL = re.compile(r"http://(?:127\.0\.0\.1|localhost|0)(?::[0-9]+)?(/.*)")
NAMED = re.compile(r"/(?:$|[A-Za-z])")
FIX = f"評価ページに無い URL を開いている。直し方: {SERVER.as_posix()} を読み、そこにある道の名前で書く"


def text_of(node: ast.expr) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def routes(tree: ast.Module) -> list[re.Pattern[str]]:
    found: list[re.Pattern[str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            texts = [text_of(side) for side in (node.left, *node.comparators)]
            found.extend(re.compile(re.escape(text)) for text in texts if text is not None and text.startswith("/"))
        elif isinstance(node, ast.Call) and ast.unparse(node.func) == "re.compile":
            texts = [text_of(argument) for argument in node.args]
            found.extend(re.compile(text) for text in texts if text is not None and text.startswith("/"))
    return found


def uses_server(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name == MODULE for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (
            node.module == MODULE or (node.module == PACKAGE and any(alias.name == "serve" for alias in node.names))
        ):
            return True
    return False


def rendered(node: ast.expr, homes: Mapping[str, str]) -> str | None:
    if not isinstance(node, ast.JoinedStr):
        return text_of(node)
    parts: list[str] = []
    for part in node.values:
        if isinstance(part, ast.FormattedValue):
            parts.append(homes.get(ast.unparse(part.value), UNKNOWN))
        else:
            parts.append(text_of(part) or "")
    return "".join(parts)


def addresses(tree: ast.Module) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            text = rendered(node.value, {})
            if text is not None and text.startswith("http://"):
                found.update((ast.unparse(target), text.removesuffix("/")) for target in node.targets)
    return found


def opened(tree: ast.Module) -> Iterator[tuple[int, str]]:
    homes = addresses(tree)
    nodes = list(ast.walk(tree))
    pieces = {id(part) for node in nodes if isinstance(node, ast.JoinedStr) for part in node.values}
    arguments = {
        id(argument)
        for node in nodes
        if isinstance(node, ast.Call) and ast.unparse(node.func) != "Path"
        for argument in (*node.args, *(keyword.value for keyword in node.keywords))
    }
    for node in nodes:
        if not isinstance(node, ast.Constant | ast.JoinedStr) or id(node) in pieces:
            continue
        text = rendered(node, homes) or ""
        address = LOCAL.fullmatch(text)
        path = address.group(1) if address is not None else text if id(node) in arguments else ""
        path = re.split(r"[?#]", path, maxsplit=1)[0]
        if NAMED.match(path):
            yield node.lineno, path


def main(names: Sequence[str]) -> int:
    known = routes(ast.parse(SERVER.read_text(encoding="utf-8")))
    wrong: list[str] = []
    for name in names:
        if not name.endswith(".py"):
            continue
        tree = ast.parse(Path(name).read_text(encoding="utf-8"))
        if uses_server(tree):
            wrong.extend(
                f"{name}:{line}: {path}"
                for line, path in opened(tree)
                if not any(route.fullmatch(path) for route in known)
            )
    if not wrong:
        return 0
    sys.stdout.write("\n".join((*wrong, FIX)) + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
