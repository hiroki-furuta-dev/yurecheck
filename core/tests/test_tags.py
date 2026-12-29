import pytest
from yurecheck.ext import arrays
from yurecheck.trace import tags
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag


def test_区間の印の番号は固定_全部0の軌跡は動作の区間と読む() -> None:
    assert {tag.name: tag.value for tag in Tag} == {"MOVE": 0, "WARMUP": 1, "IDLE": 2, "SETTLE": 3, "TELEPORT": 4}
    assert tags.read(arrays.of([0.0] * 3, "|u1")) == (Tag.MOVE,) * 3
    assert tags.read(arrays.of([0.0, 1.0, 2.0, 3.0, 4.0], "|u1")) == tuple(Tag)


def test_決まりの無い番号は拒む_動作の区間に読み替えない() -> None:
    with pytest.raises(Rejected, match=r"決まりの無い番号がある: \[5, 255\]。直し方: .*0=MOVE、.*4=TELEPORT"):
        tags.read(arrays.of([255.0, 0.0, 5.0, 5.0], "|u1"))


def test_同じ印でもリセットの境で区間を分ける_違う印をまたいでつなげない() -> None:
    marks = (Tag.SETTLE, Tag.SETTLE, Tag.SETTLE, Tag.MOVE, Tag.SETTLE, Tag.IDLE)
    settle = frozenset({Tag.SETTLE})
    assert tags.runs(marks, [(0, 6)], settle) == [(0, 3), (4, 5)]
    assert tags.runs(marks, [(0, 2), (2, 6)], settle) == [(0, 2), (2, 3), (4, 5)]
    assert tags.runs(marks, [(0, 6)], frozenset({Tag.MOVE, Tag.SETTLE})) == [(0, 5)]
    assert tags.runs(marks, [(0, 6)], frozenset({Tag.WARMUP})) == []
