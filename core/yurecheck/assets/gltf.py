import struct
from collections.abc import Mapping
from dataclasses import dataclass

from yurecheck.assets import vrm
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.npy import Block

HEADER = 12
CHUNK = 8
TYPES = {5121: ("|u1", 1), 5123: ("<u2", 2), 5125: ("<u4", 4), 5126: ("<f4", 4)}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


@dataclass(frozen=True)
class File:
    root: Mapping[str, Json]
    binary: bytes


def chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    if data[:4] != vrm.MAGIC or len(data) < HEADER or struct.unpack("<II", data[4:HEADER]) != (2, len(data)):
        raise Rejected("GLB でないか、途中で切れている。直し方: VRM 1.0 のファイルを、最後まで取り直して渡す")
    found: list[tuple[bytes, bytes]] = []
    place = HEADER
    while place < len(data):
        size = int.from_bytes(data[place : place + 4], "little")
        body = data[place + CHUNK : place + CHUNK + size]
        if len(body) != size or place + CHUNK > len(data):
            raise Rejected("GLB の中の区切りの長さが、ファイルの大きさと合わない。直し方: 書き出し直したファイルを渡す")
        found.append((data[place + 4 : place + CHUNK], body))
        place += CHUNK + size
    return found


def opened(data: bytes) -> File:
    found = dict(reversed(chunks(data)))
    if vrm.JSON_CHUNK not in found:
        raise Rejected("GLB に JSON の区切りが無い。直し方: 書き出し直したファイルを渡す")
    try:
        root = jsonvalue.table(jsonvalue.parse(found[vrm.JSON_CHUNK].decode("utf-8")))
    except UnicodeDecodeError as error:
        raise Rejected("GLB の JSON が UTF-8 でない。直し方: 書き出し直したファイルを渡す") from error
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"GLB の JSON を読めない: {error}") from error
    if root is None:
        raise Rejected("GLB の JSON が表でない。直し方: 書き出し直したファイルを渡す")
    return File(root, found.get(vrm.BINARY_CHUNK, b""))


def entry(found: Mapping[str, Json], key: str, index: int) -> Mapping[str, Json]:
    rows = jsonvalue.tables(found, key)
    if not 0 <= index < len(rows):
        raise jsonvalue.MalformedJson(f"{key} に {index} 番が無い。直し方: 0〜{len(rows) - 1} の番号を書く")
    return rows[index]


def values(file: File, index: int) -> Values:
    found = entry(file.root, "accessors", index)
    if "sparse" in found or found.get("normalized") is True or "bufferView" not in found:
        raise Rejected(
            f"accessor {index} が、差分だけの形か、整数で割合を表す形か、中身の無い形。"
            "直し方: 頂点の位置・重み・骨の番号を、普通の配列で書き出す"
        )
    view = entry(file.root, "bufferViews", jsonvalue.integer(found, "bufferView"))
    kind = TYPES.get(jsonvalue.integer(found, "componentType"))
    width = WIDTHS.get(jsonvalue.text(found, "type"))
    if kind is None or width is None:
        raise Rejected(
            f"accessor {index} の型を扱えない。直し方: 位置は float の VEC3 など、VRM の決まりの型で書き出す"
        )
    row = kind[1] * width
    if jsonvalue.number(view, "byteStride", float(row)) != row:
        raise Rejected(f"accessor {index} の配列の間に、別の値が挟まっている。直し方: 属性ごとに詰めて書き出す")
    count = jsonvalue.integer(found, "count")
    start = sum(int(jsonvalue.number(part, "byteOffset", 0.0)) for part in (view, found))
    data = file.binary[start : start + count * row]
    if count < 1 or len(data) != count * row:
        raise Rejected(f"accessor {index} が、ファイルの中身の外を指す。直し方: 書き出し直したファイルを渡す")
    return arrays.view(Block(kind[0], (count, width), data))
