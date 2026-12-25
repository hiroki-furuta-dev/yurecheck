import struct

import pytest
from yurecheck.assets import gltf
from yurecheck.assets.gltf import File
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected

DATA = dress.glb(1.0, 0.0, 0.4)
POINTS = struct.pack("<6f", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)


def packed(*parts: tuple[bytes, bytes]) -> bytes:
    body = b"".join(struct.pack("<I", len(data)) + kind + data for kind, data in parts)
    return b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body


def file(view: dict[str, Json] | None = None, **changed: Json) -> File:
    accessor: dict[str, Json] = {"bufferView": 0, "componentType": 5126, "type": "VEC3", "count": 2, **changed}
    kept = {key: value for key, value in accessor.items() if value is not None}
    return File({"accessors": [kept], "bufferViews": [{"byteOffset": 4, **(view or {})}]}, b"\0" * 4 + POINTS)


def test_入れ物からJSONと中身を取り出す() -> None:
    found = gltf.opened(DATA)
    assert "nodes" in found.root
    size = jsonvalue.integer(jsonvalue.tables(found.root, "buffers")[0], "byteLength")
    assert len(found.binary) == size


def test_中身の区切りが無いファイルは空の中身として読む() -> None:
    assert gltf.opened(packed((b"JSON", b"{} "))) == File({}, b"")


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"", "途中で切れている"),
        (b"glTF", "途中で切れている"),
        (b"PNG!" + DATA[4:], "GLB でない"),
        (DATA[:-1], "途中で切れている"),
        (DATA[:4] + struct.pack("<I", 1) + DATA[8:], "GLB でない"),
        (b"glTF" + struct.pack("<IIII", 2, 20, 9, 0), "区切りの長さ"),
        (b"glTF" + struct.pack("<III", 2, 16, 0), "区切りの長さ"),
        (packed((b"BIN\0", b"")), "JSON の区切りが無い"),
        (packed((b"JSON", b"{")), "JSON を読めない"),
        (packed((b"JSON", b"\xff")), "UTF-8 でない"),
        (packed((b"JSON", b"[]")), "表でない"),
    ],
)
def test_壊れた入れ物は拒む_読めた分だけで進まない(data: bytes, why: str) -> None:
    with pytest.raises(Rejected, match=rf"{why}.*直し方: "):
        gltf.opened(data)


def test_配列は両方の始まりの位置を足した所から読む() -> None:
    assert arrays.numbers(gltf.values(file(), 0)) == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    shifted = file({"byteOffset": 8, "byteStride": 12}, byteOffset=8, count=1)
    assert arrays.numbers(gltf.values(shifted, 0)) == (4.0, 5.0, 6.0)


@pytest.mark.parametrize(
    ("kind", "wanted"), [(5121, (0.0, 1.0, 2.0)), (5123, (256.0, 770.0, 1284.0)), (5125, (50462976.0,))]
)
def test_整数の型は下の桁が先の並びで読む(kind: int, wanted: tuple[float, ...]) -> None:
    root: dict[str, Json] = {
        "accessors": [{"bufferView": 0, "componentType": kind, "type": "SCALAR", "count": len(wanted)}],
        "bufferViews": [{}],
    }
    assert arrays.numbers(gltf.values(File(root, bytes(range(8))), 0)) == wanted


@pytest.mark.parametrize(
    ("view", "changed", "why"),
    [
        ({}, {"sparse": {}}, "差分だけの形"),
        ({}, {"normalized": True}, "割合を表す形"),
        ({}, {"bufferView": None}, "中身の無い形"),
        ({}, {"componentType": 5120}, "型を扱えない"),
        ({}, {"type": "MAT3"}, "型を扱えない"),
        ({"byteStride": 16}, {}, "別の値が挟まっている"),
        ({}, {"count": 3}, "中身の外を指す"),
        ({}, {"count": 0}, "中身の外を指す"),
    ],
)
def test_扱えない配列は拒む_別の意味で読まない(view: dict[str, Json], changed: dict[str, Json], why: str) -> None:
    with pytest.raises(Rejected, match=rf"{why}.*直し方: "):
        gltf.values(file(view, **changed), 0)


@pytest.mark.parametrize("index", [-1, 1])
def test_無い番号は拒む_負の番号を後ろから数えない(index: int) -> None:
    with pytest.raises(jsonvalue.MalformedJson, match=rf"accessors に {index} 番が無い。直し方: 0〜0 の番号を書く"):
        gltf.values(file(), index)
