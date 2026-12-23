import hashlib
import math
import struct
from pathlib import Path

import pytest
from yurecheck.ext import arrays
from yurecheck.ruler import vectors
from yurecheck.synthetic import golden, scene
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Status


def words(text: str) -> list[list[str]]:
    return [line.split(" ") for line in text.splitlines()]


def expected(text: str) -> dict[str, bytes]:
    return {row[1]: bytes.fromhex(row[2][1:]) for row in words(text) if row[0] == "expect"}


def test_JSONの試験ベクトルは値の形と正準のバイト列を並べる() -> None:
    assert golden.json_text([{"b": [1, True], "a": None}, -0.5, ""]).splitlines() == [
        "yurecheck.vectors/1.0.0",
        "kind json",
        "case",
        "table",
        "key x62",
        "list",
        "integer 1",
        "true",
        "end",
        "key x61",
        "null",
        "end",
        f"expect x{b'{"a":null,"b":[1,true]}\n'.hex()}",
        "case",
        "number -0x1.0000000000000p-1",
        "expect x2d302e350a",
        "case",
        "text x",
        "expect x22220a",
    ]


def test_数の試験ベクトルは固定と指数の書き方の境を両側から含む_言語ごとの書き方の差を拾う() -> None:
    written = {repr(value) for value in golden.number_values()}
    assert {
        "0.0001",
        "1e-05",
        "9999999999999998.0",
        "1e+16",
        "0.0",
        "-0.0",
        "5e-324",
    } <= written
    assert len(golden.number_values()) == 237
    assert all(map(math.isfinite, golden.number_values()))


def test_数の試験ベクトルの2のべきは最短の表記が桁の丸めと食い違うものを含む_丸めだけの書き手を落とす() -> None:
    uneven = [math.ldexp(1.0, power) for power in golden.UNEVEN_POWERS]
    differing = [value for value in uneven if f"{value:.{len(repr(value).split('e')[0]) - 2}e}" != repr(value)]
    assert len(differing) >= 7
    assert set(uneven) <= set(golden.number_values())


def test_SHA256の試験ベクトルは詰め物の境の長さを含む() -> None:
    rows = words(golden.digest_text())
    data = [bytes.fromhex(row[1][1:]) for row in rows if row[0] == "data"]
    assert [len(found) for found in data] == [
        0,
        1,
        3,
        55,
        56,
        63,
        64,
        65,
        119,
        120,
        1000,
    ]
    assert data[2] == bytes([0, 7, 14])
    assert [row[1] for row in rows if row[0] == "expect"] == [hashlib.sha256(found).hexdigest() for found in data]


def test_配列の試験ベクトルは値をビット列で書く_NaNの符号を言語の間で変えない() -> None:
    values = arrays.of([[1.0, -0.0, math.nan]], "<f4")
    assert golden.bits("bones/pos", values) == [
        "array bones/pos <f4 1 3",
        "bits 3f800000 80000000 7fc00000",
    ]
    assert golden.bits("dt", arrays.of([0.5], "<f8")) == [
        "array dt <f8 1",
        "bits 3fe0000000000000",
    ]
    assert golden.bits("frame_tags", arrays.of([1.0, 10.0], "|u1")) == [
        "array frame_tags |u1 2",
        "bits 01 0a",
    ]
    with pytest.raises(Rejected, match="決まった名前の配列でない: bones/unknown"):
        golden.bits("bones/unknown", values)


@pytest.mark.parametrize("name", ["trace_unity", "trace_unreal"])
def test_軌跡の試験ベクトルの答えはPythonの読み手が計測成立と読む_壊れた答えに合わせない(
    name: str, tmp_path: Path
) -> None:
    found = expected(vectors.texts()[name])
    assert len(found) == 10
    for path, data in found.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    trace = store.read(tmp_path)
    assert trace.status is Status.ESTABLISHED
    assert trace.manifest.engine_name == name.removeprefix("trace_")
    assert trace.manifest.frames == 3


def test_UEの軌跡の試験ベクトルは有限でない値と出来事を含む_診断に残す値を書き手が落とさない() -> None:
    recording = golden.broken()
    kept = arrays.block(recording.arrays["bones/pos"], "<f4").data
    whole = scene.recording("unreal", 3, 60).arrays["bones/pos"]
    assert arrays.nonfinite(recording.arrays["bones/pos"]) == 4
    assert recording.summary["nonfinite"] == 4
    assert arrays.shape(recording.arrays["bones/pos"]) == arrays.shape(whole)
    assert {item for (item,) in struct.iter_unpack("<I", kept)} >= {
        0x7FC00000,
        0xFFC00000,
        0x7F800000,
        0xFF800000,
    }
    assert store.files(recording)["events.jsonl"] == ('{"kind":"teleport","note":"瞬間移動\\n","tick":1}\n'.encode())


def test_書き出しはファイルの一覧と同じ中身をフォルダに置く(tmp_path: Path) -> None:
    recording = scene.recording("unity", 3, 60)
    store.write(tmp_path, recording)
    files = store.files(recording)
    assert {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()} == set(files)
    assert all((tmp_path / name).read_bytes() == data for name, data in files.items())
