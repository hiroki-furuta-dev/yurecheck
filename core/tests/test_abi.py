import ctypes
from typing import final

from yurecheck.ruler import abi


def test_構造体の表は欄の道筋と先頭からの位置を並べる_言語ごとの宣言を同じ表に突き合わせる() -> None:
    lines = abi.text().splitlines()
    assert lines[:5] == [
        "yurecheck.vectors/1.0.0",
        "kind abi",
        "struct yrc_rigid 56",
        "field position.x 0",
        "field position.y 8",
    ]
    assert [line for line in lines if line.startswith("struct")] == [
        "struct yrc_rigid 56",
        "struct yrc_joint 112",
        "struct yrc_frame 112",
        "struct yrc_capsule 56",
    ]
    assert lines[-1] == "field radius 48"
    assert "field center.rotation.w 104" in lines
    assert len(lines) == 2 + 4 + 7 + 14 + 14 + 7


def test_欄の位置は型の大きさと詰め物から決まる() -> None:
    @final
    class Mixed(ctypes.Structure):
        _fields_ = [("index", ctypes.c_uint32), ("place", abi.Vec3)]

    assert abi.leaves(Mixed) == [("index", 0), ("place.x", 8), ("place.y", 16), ("place.z", 24)]
