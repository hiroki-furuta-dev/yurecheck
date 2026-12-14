import io
import struct

import numpy as np
import pytest
from yurecheck.ext import arrays
from yurecheck.trace import npy
from yurecheck.trace.npy import Block, MalformedArray


def saved(values: arrays.Values) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, values)
    return buffer.getvalue()


def test_書いた配列はNumPyが同じ値で読む_外部のライブラリなしで書ける形式にする() -> None:
    values = np.arange(24, dtype=np.float64).reshape(2, 3, 4) / 7.0
    raw = npy.encode(arrays.block(values, "<f8"))
    loaded: object = np.load(io.BytesIO(raw))
    assert isinstance(loaded, np.ndarray)
    assert loaded.dtype == np.dtype("<f8")
    assert loaded.shape == (2, 3, 4)
    assert loaded.tobytes() == values.tobytes()


def test_書き出しはNumPyの保存と同じバイト列になる_書き手ごとの差を作らない() -> None:
    for descr, shape in (("<f8", (2, 3)), ("<f4", (5,)), ("|u1", (4, 1)), ("<u4", (1, 2, 3)), ("<i4", (0, 3))):
        values = np.arange(int(np.prod(shape)), dtype=np.dtype(descr)).reshape(shape)
        assert npy.encode(arrays.block(values, descr)) == saved(values)


def test_ヘッダーは64バイトの倍数で終わる_読み手が中身の位置を計算できる() -> None:
    assert len(npy.header("<f8", (2, 3))) == 128
    assert len(npy.header("<f4", (10**9, 10**9, 10**9, 10**9, 10**9, 10**9, 10**9))) == 192
    assert npy.header("|u1", (7,)).endswith(b"'shape': (7,), }" + b" " * 60 + b"\n")


def test_読んだ配列は型と形と中身を保つ() -> None:
    values = np.array([[1.5, -2.0], [0.25, 4.0]], dtype=np.float32)
    found = npy.decode(saved(values))
    assert found == Block("<f4", (2, 2), values.tobytes())
    assert arrays.view(found).tolist() == [[1.5, -2.0], [0.25, 4.0]]
    assert arrays.floats(arrays.view(found)).dtype == np.dtype("<f8")


def test_ビッグエンディアンの配列は読まない_バイトの順の取り違えを値のずれにしない() -> None:
    with pytest.raises(MalformedArray, match="対応しない型: >f8"):
        npy.decode(saved(np.zeros((2,), dtype=">f8")))
    with pytest.raises(MalformedArray, match="対応しない型: <f2"):
        npy.encode(Block("<f2", (1,), b"\x00\x00"))


def test_列優先の配列は読まない_軸の順の取り違えを値のずれにしない() -> None:
    with pytest.raises(MalformedArray, match="列優先"):
        npy.decode(saved(np.asfortranarray(np.zeros((2, 3)))))


def test_途中で切れた配列は読まない_欠けた値を0で埋めない() -> None:
    raw = saved(np.zeros((2, 3), dtype=np.float64))
    with pytest.raises(MalformedArray, match="中身が 40 バイトで、形 \\(2, 3\\) と型 <f8 から決まる 48 バイトと違う"):
        npy.decode(raw[:-8])
    with pytest.raises(MalformedArray, match="中身が 56 バイト"):
        npy.decode(raw + b"\x00" * 8)
    with pytest.raises(MalformedArray, match="ヘッダーの書き方が決まりと違う"):
        npy.decode(raw[:100])
    with pytest.raises(MalformedArray, match="中身が 8 バイトで、形 \\(2,\\) と型 <f8 から決まる 16 バイトと違う"):
        npy.encode(Block("<f8", (2,), b"\x00" * 8))


def test_先頭の印と版が違うファイルは読まない() -> None:
    raw = saved(np.zeros((1,), dtype=np.float64))
    with pytest.raises(MalformedArray, match="先頭の印が無い"):
        npy.decode(b"\x93NUMPY\x02\x00" + raw[8:])
    with pytest.raises(MalformedArray, match="先頭の印が無い"):
        npy.decode(raw[:9])
    with pytest.raises(MalformedArray, match="先頭の印が無い"):
        npy.decode(b"")


def reheadered(text: str) -> bytes:
    body = text.encode("ascii")
    return npy.MAGIC + struct.pack("<H", len(body)) + body + b"\x00" * 8


def test_ヘッダーの書き方が決まりと違う配列は読まない_書き手の実装の差を見つける() -> None:
    good = "{'descr': '<f8', 'fortran_order': False, 'shape': (1,), }"
    assert npy.decode(reheadered(good + " " * 60 + "\n")) == Block("<f8", (1,), b"\x00" * 8)
    with pytest.raises(MalformedArray, match="ヘッダーの書き方が決まりと違う"):
        npy.decode(reheadered(good + " " * 12 + "\n"))
    with pytest.raises(MalformedArray, match="ヘッダーの書き方が決まりと違う"):
        npy.decode(reheadered(good.replace("'descr'", '"descr"') + " " * 60 + "\n"))
    with pytest.raises(MalformedArray, match="形の書き方が決まりと違う: \\(1\\)"):
        npy.decode(reheadered(good.replace("(1,)", "(1)") + " " * 61 + "\n"))
    with pytest.raises(MalformedArray, match="形の書き方が決まりと違う: \\(\\)"):
        npy.decode(reheadered(good.replace("(1,)", "()") + " " * 62 + "\n"))


def test_0次元と負の大きさの配列は書かない() -> None:
    with pytest.raises(MalformedArray, match="形が書けない: \\(\\)"):
        npy.encode(Block("<f8", (), b"\x00" * 8))
    with pytest.raises(MalformedArray, match="形が書けない: \\(-1, 2\\)"):
        npy.encode(Block("<f8", (-1, 2), b""))
