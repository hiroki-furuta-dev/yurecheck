from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import record
from yurecheck.rating.record import Defect, Group, Key, Kind, Pair, Single, Viewing, Who
from yurecheck.trace.manifest import Rejected

COMMON: dict[str, Json] = {
    "schema": "yurecheck.rating/1.0.0",
    "session_id": "s01",
    "rater_id": "r01",
    "group": "creator",
    "answered_at": "2026-01-02T03:04:05Z",
    "plays": 2,
    "watch_s": 6.5,
}
SINGLE: dict[str, Json] = {
    **COMMON,
    "kind": "single",
    "item_id": "0a0a0a0a",
    "repeat": False,
    "score": 2,
    "defects": ["penetration", "stiff"],
    "severity": 3,
    "moment_s": 1,
}
PAIR: dict[str, Json] = {
    **COMMON,
    "kind": "pair",
    "item_id": "cccccccc",
    "repeat": False,
    "shown": ["0a0a0a0a", "0b0b0b0b"],
    "choice": -3,
}


def lines(*rows: Json) -> str:
    return "".join(jsonvalue.canonical(row) for row in rows)


def test_単体と2本比較の回答を読む() -> None:
    who = Who("s01", "r01", Group.CREATOR)
    seen = Viewing("2026-01-02T03:04:05Z", 2, 6.5)
    assert record.answer(SINGLE) == Single(
        who, Key(Kind.SINGLE, "0a0a0a0a", False), seen, 2, (Defect.PENETRATION, Defect.STIFF), 3, 1.0
    )
    assert record.answer(PAIR) == Pair(who, Key(Kind.PAIR, "cccccccc", False), seen, ("0a0a0a0a", "0b0b0b0b"), -3)


@pytest.mark.parametrize(
    ("base", "changes"),
    [
        (SINGLE, {"score": 1}),
        (SINGLE, {"score": 5, "defects": [], "severity": None, "moment_s": None}),
        (SINGLE, {"score": None, "defects": [defect.value for defect in Defect], "severity": 1}),
        (SINGLE, {"repeat": True, "group": "viewer", "plays": 0, "watch_s": 0, "moment_s": 0}),
        (SINGLE, {"moment_s": 86400, "answered_at": "2026-01-02T03:04:05.678+00:00"}),
        (PAIR, {"choice": 3}),
        (PAIR, {"choice": 0}),
        (PAIR, {"choice": None}),
    ],
)
def test_範囲の端の値を受け取り書いて読むと同じ回答に戻る(
    tmp_path: Path, base: dict[str, Json], changes: dict[str, Json]
) -> None:
    path = tmp_path / "results" / "ratings" / "s01.jsonl"
    found = record.answer({**base, **changes})
    record.append(path, found)
    assert record.read(path) == (found,)
    assert record.table(found) == {**base, **changes}


@pytest.mark.parametrize(
    ("base", "changes", "told"),
    [
        (SINGLE, {"schema": "yurecheck.rating/2.0.0"}, "知らない形式の版"),
        (SINGLE, {"session_id": "../s"}, "セッションの名前"),
        (SINGLE, {"rater_id": "someone@example.com"}, "評価者の番号でない"),
        (SINGLE, {"rater_id": "hanako"}, "評価者の番号でない"),
        (SINGLE, {"rater_id": 1}, "rater_id が文字列でない"),
        (SINGLE, {"group": "artist"}, "group に使えない値"),
        (SINGLE, {"kind": "triple"}, "kind に使えない値"),
        (SINGLE, {"kind": ["single"]}, "kind に使えない値"),
        (SINGLE, {"item_id": ""}, "item_id が空"),
        (SINGLE, {"repeat": 0}, "repeat が真偽値でない"),
        (SINGLE, {"score": 0}, "score が範囲の外"),
        (SINGLE, {"score": 6}, "score が範囲の外"),
        (SINGLE, {"score": True}, "score が整数でない"),
        (SINGLE, {"score": 2.0}, "score が整数でない"),
        (SINGLE, {"defects": ["ugly"]}, "defects に使えない値"),
        (SINGLE, {"defects": ["stiff", "stiff"]}, "同じ種類が2回"),
        (SINGLE, {"defects": "stiff"}, "defects が配列でない"),
        (SINGLE, {"severity": 0}, "severity が範囲の外"),
        (SINGLE, {"severity": 4}, "severity が範囲の外"),
        (SINGLE, {"moment_s": -0.1}, "moment_s が秒数でない"),
        (SINGLE, {"moment_s": 86401}, "moment_s が秒数でない"),
        (SINGLE, {"moment_s": True}, "moment_s が秒数でない"),
        (SINGLE, {"plays": -1}, "plays が負"),
        (SINGLE, {"plays": 1.5}, "plays が整数でない"),
        (SINGLE, {"watch_s": -1}, "watch_s が秒数でない"),
        (SINGLE, {"watch_s": None}, "watch_s が秒数でない"),
        (SINGLE, {"answered_at": "2026-01-02T03:04:05"}, "UTC の時刻でない"),
        (SINGLE, {"answered_at": "2026-01-02T03:04:05+09:00"}, "UTC の時刻でない"),
        (SINGLE, {"answered_at": "きょう"}, "UTC の時刻でない"),
        (SINGLE, {"name": "x"}, "決まりに無い項目がある: name"),
        (SINGLE, {"choice": 1}, "決まりに無い項目がある: choice"),
        (PAIR, {"choice": -4}, "choice が範囲の外"),
        (PAIR, {"choice": 4}, "choice が範囲の外"),
        (PAIR, {"shown": ["0a0a0a0a"]}, "違う動画 2 本の組でない"),
        (PAIR, {"shown": ["0a0a0a0a", "0a0a0a0a"]}, "違う動画 2 本の組でない"),
        (PAIR, {"shown": ["0a0a0a0a", ""]}, "違う動画 2 本の組でない"),
        (PAIR, {"shown": ["0a0a0a0a", 3]}, "違う動画 2 本の組でない"),
    ],
)
def test_決まりに合わない値は直し方を添えて拒む(base: dict[str, Json], changes: dict[str, Json], told: str) -> None:
    with pytest.raises(Rejected, match=f"{told}.*直し方: "):
        record.answer({**base, **changes})


@pytest.mark.parametrize("base", [SINGLE, PAIR])
def test_必須の項目はどれが欠けても拒む(base: dict[str, Json]) -> None:
    for key in base:
        with pytest.raises(Rejected, match=rf"{key}.*直し方: "):
            record.answer({name: value for name, value in base.items() if name != key})
    with pytest.raises(Rejected, match="回答が表でない"):
        record.answer([base])


def test_1行に1回答ずつ足し前の行を残す(tmp_path: Path) -> None:
    path = tmp_path / "s01.jsonl"
    record.append(path, record.answer(SINGLE))
    record.append(path, record.answer(PAIR))
    assert path.read_bytes().decode("utf-8") == lines({**SINGLE, "moment_s": 1.0}, PAIR)
    assert [answer.key.kind for answer in record.read(path)] == [Kind.SINGLE, Kind.PAIR]


def test_型だけ合う範囲外の回答は書く前に拒みファイルを作らない(tmp_path: Path) -> None:
    good = record.answer(SINGLE)
    bad = Single(good.who, good.key, good.viewing, 9, (), None, None)
    with pytest.raises(Rejected, match="score が範囲の外"):
        record.append(tmp_path / "s01.jsonl", bad)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("text", "told"),
    [
        (lines(SINGLE) + "\n", "2 行目: JSON として読めない"),
        (lines(SINGLE, {**PAIR, "choice": 9}), "2 行目: choice が範囲の外"),
        (lines(SINGLE, {**SINGLE, "score": 4}), "2 行目: 同じ課題の回答が2回"),
        (lines(SINGLE) + '{"schema"', "最後の行が改行で終わっていない"),
        ('{"score": NaN}\n', "1 行目: JSON に無い値"),
        ("[" * 2000 + "]" * 2000 + "\n", "1 行目: JSON の数か入れ子が大きすぎる"),
        ("9" * 5000 + "\n", "1 行目: JSON の数か入れ子が大きすぎる"),
    ],
)
def test_壊れた記録は行の番号を添えて拒む(tmp_path: Path, text: str, told: str) -> None:
    path = tmp_path / "s01.jsonl"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(Rejected, match=f"{told}.*直し方: "):
        record.read(path)


def test_再提示と別の評価者の回答は同じ課題でも重なりと見なさない(tmp_path: Path) -> None:
    path = tmp_path / "s01.jsonl"
    path.write_text(lines(SINGLE, {**SINGLE, "repeat": True}, {**SINGLE, "rater_id": "r02"}), encoding="utf-8")
    assert len(record.read(path)) == 3


def test_無い記録とUTF8でない記録は拒み空の記録は0件と読む(tmp_path: Path) -> None:
    path = tmp_path / "s01.jsonl"
    with pytest.raises(Rejected, match="回答の記録を読めない"):
        record.read(path)
    path.write_bytes(b"\xff\n")
    with pytest.raises(Rejected, match="回答の記録を読めない"):
        record.read(path)
    path.write_bytes(b"")
    assert record.read(path) == ()
