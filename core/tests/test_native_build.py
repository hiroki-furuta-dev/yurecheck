from yurecheck.trace import manifest

BUILD = manifest.SCHEMAS.parent / "native" / "CMakeLists.txt"


def test_参照のビルドは浮動小数の縮約を切る_FMAの有無で物差しと答えを変えない() -> None:
    lines = [line.strip() for line in BUILD.read_text(encoding="utf-8").splitlines()]
    assert "add_compile_options(-ffp-contract=off)" in lines
    assert "add_compile_options(/fp:precise)" in lines
    assert lines.index("if(MSVC)") < lines.index("add_compile_options(/fp:precise)") < lines.index("else()")
    assert lines.index("else()") < lines.index("add_compile_options(-ffp-contract=off)") < lines.index("endif()")
    assert lines.index("endif()") < min(index for index, line in enumerate(lines) if line.startswith("add_library("))


def test_参照のビルドはコンパイラの独自の拡張を使わない_コンパイラで答えを変えない() -> None:
    text = BUILD.read_text(encoding="utf-8")
    assert "set(CMAKE_CXX_EXTENSIONS OFF)" in text
    assert "set(CMAKE_CXX_STANDARD_REQUIRED ON)" in text
    assert "-ffast-math" not in text
    assert "/fp:fast" not in text


def test_MSVCにはソースがUTF8だと伝える_日本語の文を機械の文字コードで読ませない() -> None:
    lines = [line.strip() for line in BUILD.read_text(encoding="utf-8").splitlines()]
    assert lines.index("if(MSVC)") < lines.index("add_compile_options(/utf-8)") < lines.index("else()")
