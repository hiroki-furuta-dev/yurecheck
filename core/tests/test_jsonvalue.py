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


def test_欄の取り出しは型が違えば欄の名前を添えて拒む_真偽を整数として通さない() -> None:
    found: dict[str, jsonvalue.Json] = {"t": {"a": 1}, "l": [1, 2], "s": "x", "i": 3, "b": True, "f": 1.5}
    assert jsonvalue.member(found, "t") == {"a": 1}
    assert jsonvalue.sequence(found, "l") == [1, 2]
    assert jsonvalue.text(found, "s") == "x"
    assert jsonvalue.integer(found, "i") == 3
    with pytest.raises(jsonvalue.MalformedJson, match="l が表でない"):
        jsonvalue.member(found, "l")
    with pytest.raises(jsonvalue.MalformedJson, match="s が配列でない"):
        jsonvalue.sequence(found, "s")
    with pytest.raises(jsonvalue.MalformedJson, match="i が文字列でない"):
        jsonvalue.text(found, "i")
    with pytest.raises(jsonvalue.MalformedJson, match="b が整数でない"):
        jsonvalue.integer(found, "b")
    with pytest.raises(jsonvalue.MalformedJson, match="f が整数でない"):
        jsonvalue.integer(found, "f")
    with pytest.raises(jsonvalue.MalformedJson, match="none が整数でない"):
        jsonvalue.integer(found, "none")


def test_行列の欄は数の行の並びとして読む_真偽や文字列の混じった行列を数にしない() -> None:
    found: dict[str, jsonvalue.Json] = {
        "m": [[1, 0.5], [2, -3.25]],
        "bad": [[1, True]],
        "text": [[1, "2"]],
        "flat": [1, 2],
    }
    assert jsonvalue.matrix(found, "m") == ((1.0, 0.5), (2.0, -3.25))
    for key in ("bad", "text", "flat"):
        with pytest.raises(jsonvalue.MalformedJson, match=f"{key} が数の行列でない"):
            jsonvalue.matrix(found, key)
    with pytest.raises(jsonvalue.MalformedJson, match="none が配列でない"):
        jsonvalue.matrix(found, "none")
