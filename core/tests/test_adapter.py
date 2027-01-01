import re
from pathlib import Path

from yurecheck.engine.job import Tool
from yurecheck.ext import jsonvalue
from yurecheck.judge import thresholds
from yurecheck.synthetic import cloth
from yurecheck.trace import manifest

ADAPTER = manifest.SCHEMAS.parent / "engines" / "unity" / "com.yurecheck.runner"
MAGICA_ADAPTER = ADAPTER.with_name("com.yurecheck.magica")
CLOTH_ADAPTER = ADAPTER.with_name("com.yurecheck.cloth")
UE_ADAPTER = manifest.SCHEMAS.parent / "engines/ue/host/Plugins/Yurecheck/Source/Yurecheck/Private"
FUNCTION = re.compile(r"^\s+(?:public|private|internal|protected)\b[^=;(\n]*\(", re.MULTILINE)
UE_FUNCTION = re.compile(r"^(?: {4})?(?!(?:if|for|while|switch|return)\b)[\w\[~][^\n;={}()]*\([^;{}]*\{", re.MULTILINE)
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
UE_SAMPLE = """
constexpr int SIZE = 3;

template <typename Item> std::vector<Item> items(int size) {
    if (size > SIZE) {
        refuse(size);
    }
    return std::vector<Item>(size);
}

Rig::Rig(int size)
    : size_(size) {}

class Module final : public Base {
  public:
    void start() override { use(SIZE); }
    int count() const;
};

IMPLEMENT_MODULE(Module, Sample)
"""


def sources(adapter: Path = ADAPTER) -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(adapter.rglob("*.cs"))}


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


def test_MagicaClothの接着は行数と関数の数の上限を超えず数学の計算を置かない() -> None:
    lines, found = thresholds.load(), sources(MAGICA_ADAPTER)
    assert set(found) == {"BuildPump.cs", "MagicaDrive.cs", "MagicaMeshTool.cs", "MagicaTool.cs"}
    size = sum(len(text.splitlines()) for text in found.values())
    functions = sum(len(FUNCTION.findall(text)) for text in found.values())
    assert 0 < size <= lines.value("J03.magica_adapter_lines")
    assert 0 < functions <= lines.value("J03.magica_adapter_functions")
    assert {name: CALCULATION.findall(text) for name, text in found.items() if CALCULATION.search(text)} == {}


def test_MagicaClothの接着の上限は仮の状態で台帳にある() -> None:
    found = thresholds.load().entries
    for key, value in (("J03.magica_adapter_lines", 350.0), ("J03.magica_adapter_functions", 33.0)):
        assert (found[key].value, found[key].state) == (value, thresholds.State.PROVISIONAL)
        assert "決め直す" in found[key].basis


def test_MagicaClothの接着は自作の文字のファイルだけを置き受け口は中身を名前で見せるだけで依らない() -> None:
    files = {path for path in MAGICA_ADAPTER.rglob("*") if path.is_file() and path.suffix != ".meta"}
    assert {path.suffix for path in files} == {".asmdef", ".cs", ".json", ".rsp"}
    written = (MAGICA_ADAPTER / "Runtime" / "Yurecheck.Magica.asmdef").read_text(encoding="utf-8")
    definition = jsonvalue.table(jsonvalue.parse(written)) or {}
    assert definition["defineConstraints"] == ["MAGICACLOTH2"]
    shown = sources()["AssemblyInfo.cs"]
    assert f'InternalsVisibleTo("{jsonvalue.text(definition, "name")}")' in shown
    assert [name for name, text in sources().items() if "MagicaCloth" in text] == []


def test_MagicaClothの布は試験の布の名前とピンと重力をPythonとそろえる() -> None:
    written = sources(MAGICA_ADAPTER)["MagicaMeshTool.cs"]
    assert f'Worn = "{cloth.ID}";' in written
    assert f"Pins = {{ {', '.join(map(str, cloth.sheet().pins))} }};" in written
    assert f'MeshTool = "{Tool.MAGICACLOTH2_MESH}";' in written
    assert f"Gravity = {-cloth.GRAVITY[1]}f;" in written


def test_布の接着は行数と関数の数の上限を超えず数学の計算を置かない() -> None:
    lines, found = thresholds.load(), sources(CLOTH_ADAPTER)
    assert set(found) == {"ClothTool.cs"}
    size = sum(len(text.splitlines()) for text in found.values())
    functions = sum(len(FUNCTION.findall(text)) for text in found.values())
    assert 0 < size <= lines.value("J03.cloth_adapter_lines")
    assert 0 < functions <= lines.value("J03.cloth_adapter_functions")
    assert {name: CALCULATION.findall(text) for name, text in found.items() if CALCULATION.search(text)} == {}


def test_布の接着の上限は仮の状態で台帳にある() -> None:
    found = thresholds.load().entries
    for key, value in (("J03.cloth_adapter_lines", 130.0), ("J03.cloth_adapter_functions", 12.0)):
        assert (found[key].value, found[key].state) == (value, thresholds.State.PROVISIONAL)
        assert "決め直す" in found[key].basis


def test_布の接着は試験の布の名前とピンをPythonとそろえ受け口は中身を名前で見せる() -> None:
    written = sources(CLOTH_ADAPTER)["ClothTool.cs"]
    assert f'Worn = "{cloth.ID}";' in written
    assert f"Pins = {{ {', '.join(map(str, cloth.sheet().pins))} }};" in written
    assert f'Name = "{Tool.UNITY_CLOTH}";' in written
    definition = jsonvalue.table(
        jsonvalue.parse((CLOTH_ADAPTER / "Runtime" / "Yurecheck.UnityCloth.asmdef").read_text(encoding="utf-8"))
    )
    assert f'InternalsVisibleTo("{jsonvalue.text(definition or {}, "name")}")' in sources()["AssemblyInfo.cs"]


def test_UEの接着は行数と中身のある関数の数の上限を超えない_計算はライブラリへ移す() -> None:
    lines = thresholds.load()
    found = {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(UE_ADAPTER.rglob("*"))
        if path.suffix in {".h", ".cpp"}
    }
    assert {"Avatar.cpp", "BoneRig.cpp", "BoneRig.h", "Received.cpp", "YurecheckModule.cpp"} <= set(found)
    assert {"AnimDynamicsTool.cpp", "ChaosClothRig.cpp", "Stepping.cpp"} <= set(found)
    assert {"ChainTool.cpp", "ChainTool.h", "KawaiiTool.cpp", "KawaiiTool.h"} <= set(found)
    size = sum(len(text.splitlines()) for text in found.values())
    functions = sum(len(UE_FUNCTION.findall(text)) for text in found.values())
    assert 0 < size <= lines.value("J03.ue_adapter_lines")
    assert 0 < functions <= lines.value("J03.ue_adapter_functions")
    counted = [match.group().split("(")[0] for match in UE_FUNCTION.finditer(UE_SAMPLE)]
    assert counted == ["template <typename Item> std::vector<Item> items", "Rig::Rig", "    void start"]


def test_KawaiiPhysicsはリポジトリに入れず置いてある時だけ受け口につなぐ() -> None:
    root, plugin = manifest.SCHEMAS.parent, UE_ADAPTER.parents[2]
    kept = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "engines/ue/host/Plugins/KawaiiPhysics/" in kept
    written = jsonvalue.table(jsonvalue.parse((plugin / "Yurecheck.uplugin").read_text(encoding="utf-8"))) or {}
    (wanted,) = [entry for entry in jsonvalue.tables(written, "Plugins") if entry["Name"] == "KawaiiPhysics"]
    assert (wanted["Enabled"], wanted["Optional"]) == (True, True)
    rules = (UE_ADAPTER.parent / "Yurecheck.Build.cs").read_text(encoding="utf-8")
    assert '"WITH_KAWAII_PHYSICS=" + (Kawaii ? "1" : "0")' in rules
    for name in ("KawaiiTool.cpp", "KawaiiTool.h"):
        text = (UE_ADAPTER / name).read_text(encoding="utf-8")
        assert text.index("#if WITH_KAWAII_PHYSICS") < text.index("namespace") < text.rindex("#endif")


def test_UEの接着の上限は仮の状態で台帳にある() -> None:
    found = thresholds.load().entries
    for key, value in (("J03.ue_adapter_lines", 1200.0), ("J03.ue_adapter_functions", 70.0)):
        assert (found[key].value, found[key].state) == (value, thresholds.State.PROVISIONAL)
        assert "決め直す" in found[key].basis
