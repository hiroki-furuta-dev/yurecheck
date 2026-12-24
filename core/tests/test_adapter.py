import re

from yurecheck.judge import thresholds
from yurecheck.trace import manifest

ADAPTER = manifest.SCHEMAS.parent / "engines" / "unity" / "com.yurecheck.runner"
FUNCTION = re.compile(r"^\s+(?:public|private|internal|protected)\b[^=;(\n]*\(", re.MULTILINE)
CALCULATION = re.compile(r"\b(?:Mathf?|math)\.\w+\(|\b(?:Dot|Cross|Slerp|Lerp|Inverse)\(")
SAMPLE = """
    internal sealed class Sample
    {
        private const int Size = 3;
        private readonly int[] kept = Make(Size);

        public Sample(int size)
        {
            Use(size);
        }

        private static string Name(
            int place) => $"{place}";
    }
"""


def sources() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(ADAPTER.rglob("*.cs"))}


def test_接着のフォルダは行数と関数の数の上限を超えない_計算はライブラリへ移す() -> None:
    lines, found = thresholds.load(), sources()
    assert {"Runner.cs", "TransformRig.cs", "UniVrmTool.cs", "Received.cs", "Builder.cs"} <= set(found)
    size = sum(len(text.splitlines()) for text in found.values())
    functions = sum(len(FUNCTION.findall(text)) for text in found.values())
    assert 0 < size <= lines.value("J03.adapter_lines")
    assert 0 < functions <= lines.value("J03.adapter_functions")


def test_関数の数え方は宣言だけを数え定数と欄と呼び出しを数えない() -> None:
    found = [match.group().strip() for match in FUNCTION.finditer(SAMPLE)]
    assert found == ["public Sample(", "private static string Name("]


def test_接着に数学の計算を置かない_エンジンごとに違う式を持たせない() -> None:
    assert {name: CALCULATION.findall(text) for name, text in sources().items() if CALCULATION.search(text)} == {}
    assert CALCULATION.search("float turned = Mathf.Sin(angle);") is not None
    assert CALCULATION.search("using Unity.Mathematics;") is None


def test_接着の上限は仮の状態で台帳にある() -> None:
    found = thresholds.load().entries
    for key, value in (("J03.adapter_lines", 400.0), ("J03.adapter_functions", 30.0)):
        assert (found[key].value, found[key].state) == (value, thresholds.State.PROVISIONAL)
