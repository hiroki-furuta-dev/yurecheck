import pytest
from yurecheck.ext import jsonvalue


def test_同じキーが2回ある目録は読まない_後の値が黙って勝つのを防ぐ() -> None:
    with pytest.raises(jsonvalue.MalformedJson, match="同じキーが2回ある: fps"):
        jsonvalue.parse('{"fps": 60, "fps": 30}')
    assert jsonvalue.parse('{"fps": 60, "frames": 30}') == {"fps": 60, "frames": 30}


def test_NaNと無限大を書いたJSONは読まない_読めない値を数として通さない() -> None:
    with pytest.raises(jsonvalue.MalformedJson, match="JSON に無い値がある: NaN"):
        jsonvalue.parse('{"x": NaN}')
    with pytest.raises(jsonvalue.MalformedJson, match="JSON に無い値がある: -Infinity"):
        jsonvalue.parse("[-Infinity]")
    with pytest.raises(jsonvalue.MalformedJson, match=r"\$\.x\[1\] が有限の数でない"):
        jsonvalue.checked({"x": [0.5, float("inf")]})


def test_壊れたJSONは位置を添えて読まない() -> None:
    with pytest.raises(jsonvalue.MalformedJson, match="JSON として読めない"):
        jsonvalue.parse('{"x": ')


def test_JSONの値でないものは場所を添えて拒む_境の層で型を確かめる() -> None:
    with pytest.raises(jsonvalue.MalformedJson, match=r"\$\.a が JSON の値でない: set"):
        jsonvalue.checked({"a": {1, 2}})
    with pytest.raises(jsonvalue.MalformedJson, match=r"\$ のキーが文字列でない: 1"):
        jsonvalue.checked({1: "a"})
    mixed: object = {"a": [None, True, 1, 1.5, "s", {"b": [2]}]}
    assert jsonvalue.checked(mixed) == {"a": [None, True, 1, 1.5, "s", {"b": [2]}]}


def test_表と配列の取り出しは形が違えば無しを返す_文字列を配列として扱わない() -> None:
    assert jsonvalue.table({"a": 1}) == {"a": 1}
    assert jsonvalue.table([1]) is None
    assert jsonvalue.items([1, 2]) == [1, 2]
    assert jsonvalue.items("ab") is None
    assert jsonvalue.items({"a": 1}) is None


def test_書き出しはキーの順と区切りを固定する_別の言語の書き手と同じバイト列にする() -> None:
    assert jsonvalue.canonical({"b": [1, 2.5, "あ"], "a": None}) == '{"a":null,"b":[1,2.5,"あ"]}\n'
    with pytest.raises(ValueError, match="Out of range float values"):
        jsonvalue.canonical(float("nan"))
