from yurecheck.trace import layout
from yurecheck.trace.layout import Layout


def test_配列の名前から型と形の決まりが決まる_書き手ごとに型を選ばせない() -> None:
    assert layout.of("dt") == Layout("<f8", ())
    assert layout.of("bones/final") == Layout("<f8", (None, 3, 4))
    assert layout.of("mesh/render/skirt") == Layout("<f4", (None, 3))
    assert layout.of("check/body/12") == Layout("<f4", (3,), per_frame=False)
    assert layout.of("bones/world") is None
    assert layout.of("mesh/render") is None


def test_決まりと違う型と形の配列は理由を返す() -> None:
    assert layout.problem("bones/world", "<f8", (4, 2), 4) == "決まった名前の配列でない"
    assert layout.problem("dt", "<f4", (4,), 4) == "型が <f4 で、決まりの <f8 と違う"
    assert layout.problem("dt", "<f8", (4, 1), 4) == "形が (4, 1) で、決まりの1次元と違う"
    assert layout.problem("bones/pos", "<f4", (4, 2), 4) == "形が (4, 2) で、決まりの (*, *, 3) と違う"
    assert layout.problem("bones/pos", "<f4", (4, 2, 4), 4) == "形が (4, 2, 4) で、決まりの (*, *, 3) と違う"
    assert (
        layout.problem("bones/primary", "<f8", (4, 2, 4, 4), 4) == "形が (4, 2, 4, 4) で、決まりの (*, *, 3, 4) と違う"
    )
    assert layout.problem("bones/pos", "<f4", (4, 2, 3), 4) is None
    assert layout.problem("bones/pos", "<f4", (4, 9, 3), 4) is None


def test_フレームごとの配列は先頭の次元が目録のフレーム数と一致する_間引いた検算の配列は別() -> None:
    assert layout.problem("dt", "<f8", (5,), 4) == "先頭の次元が 5 で、目録のフレーム数 4 と違う"
    assert layout.problem("dt", "<f8", (4,), 4) is None
    assert layout.problem("check/body/2", "<f4", (100, 3), 4) is None
    assert layout.problem("check/spring/2", "<f4", (100, 2), 4) == "形が (100, 2) で、決まりの (*, 3) と違う"
