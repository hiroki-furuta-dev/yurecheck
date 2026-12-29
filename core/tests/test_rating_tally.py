import pytest
from yurecheck.rating import tally
from yurecheck.rating.record import Group, Key, Kind, Pair, Single, Viewing, Who
from yurecheck.rating.tally import Agreement, Counts, Verdict
from yurecheck.trace.manifest import Rejected

SEEN = Viewing("2026-01-02T03:04:05Z", 1, 3.0)


def single(name: str, score: int | None, repeat: bool = False, rater: str = "r01") -> Single:
    who = Who("s01", rater, Group.VIEWER)
    return Single(who, Key(Kind.SINGLE, name, repeat), SEEN, score, (), None, None)


def pair(choice: int | None) -> Pair:
    return Pair(Who("s01", "r01", Group.VIEWER), Key(Kind.PAIR, "c", False), SEEN, ("a", "b"), choice)


def test_2以下を不良_3以上を良_nullを判定不能にする() -> None:
    assert [tally.verdict(score) for score in (1, 2, 3, 5, None)] == [
        Verdict.BAD,
        Verdict.BAD,
        Verdict.GOOD,
        Verdict.GOOD,
        Verdict.UNDECIDED,
    ]


def test_動画ごとの数は初回の単体の回答だけを数える() -> None:
    answers = [
        single("a", 2),
        single("a", 4, rater="r02"),
        single("a", 5, rater="r03"),
        single("a", 1, repeat=True),
        single("b", None),
        pair(1),
    ]
    assert tally.by_video(answers) == {"a": Counts(2, 1, 0), "b": Counts(0, 0, 1)}


def test_自己一致率は同じ評価者の初回と再提示を比べ判定不能を分けて数える() -> None:
    answers = [
        single("a", 4),
        single("a", 4, repeat=True),
        single("b", 5),
        single("b", 3, repeat=True),
        single("c", 3),
        single("c", 2, repeat=True),
        single("d", None),
        single("d", 2, repeat=True),
        single("e", 1),
        single("f", 1, rater="r02"),
        single("f", 1, repeat=True),
        single("g", 2),
        single("g", 1, repeat=True),
        pair(0),
    ]
    found = tally.self_agreement(answers)
    assert found == Agreement(4, 1, 3, 1)
    assert found.score_rate == 0.25
    assert found.verdict_rate == 0.75


def test_比べる組が無ければ自己一致率を出さない() -> None:
    found = tally.self_agreement([single("a", 4)])
    assert found == Agreement(0, 0, 0, 0)
    assert found.score_rate is None
    assert found.verdict_rate is None


def test_2本比較の寄りを左右に依らず動画への好みに直す() -> None:
    assert tally.leaning(pair(-2), "a") == 2
    assert tally.leaning(pair(-2), "b") == -2
    assert tally.leaning(pair(None), "a") is None
    with pytest.raises(Rejected, match="出していない動画: z。直し方: "):
        tally.leaning(pair(1), "z")
