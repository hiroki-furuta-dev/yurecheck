import random
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ext import stats
from yurecheck.ext.stats import Confusion, Measure
from yurecheck.judge import calibration
from yurecheck.judge.calibration import Consensus, Metric, Plan, Rule
from yurecheck.rating import bundle, record
from yurecheck.rating.bundle import Material, Origin, Secret, SecretKey
from yurecheck.rating.record import Group, Key, Kind, Pair, Single, Viewing, Who
from yurecheck.rating.tally import Verdict
from yurecheck.trace.manifest import Rejected

SEEN = Viewing("2026-01-02T03:04:05Z", 1, 3.0)
DENT = Metric("dent")
SWAY = Metric("sway", higher_is_worse=False)
NOISE = Metric("noise")
PLAN = Plan(
    (DENT, SWAY, NOISE),
    frozenset(f"b{index}" for index in range(6)),
    frozenset(f"m{index}" for index in range(4)),
    resamples=400,
)


def single(
    name: str,
    score: int | None,
    rater: str = "r01",
    repeat: bool = False,
    group: Group = Group.CREATOR,
    session: str = "s01",
) -> Single:
    return Single(Who(session, rater, group), Key(Kind.SINGLE, name, repeat), SEEN, score, (), None, None)


def secret(name: str, body: str, motion: str, **metrics: float | None) -> Secret:
    return Secret(name, Origin(f"run-{name}", body, motion, "v", metrics))


def label(body: int, motion: int) -> int:
    return (body + motion) % 2


def grid(bodies: int, motions: int) -> tuple[Secret, ...]:
    chance = random.Random(4)
    return tuple(
        secret(
            f"{body:04x}{motion:04x}",
            f"b{body}",
            f"m{motion}",
            dent=label(body, motion) + chance.random() / 2,
            sway=3.0 - label(body, motion) - chance.random() / 2,
            noise=chance.random(),
        )
        for body in range(bodies)
        for motion in range(motions)
    )


def answers(videos: tuple[Secret, ...], raters: int = 5) -> list[Single]:
    chance = random.Random(9)
    found: list[Single] = []
    for item in videos:
        bad = label(int(item.origin.body[1:]), int(item.origin.motion[1:]))
        wrong = chance.randrange(raters * 2)
        for index in range(raters):
            said = 1 - bad if index == wrong else bad
            found.append(single(item.video_id, 2 if said else 4, f"r{index}"))
    return found


VIDEOS = grid(12, 8)
KEY = SecretKey(0, VIDEOS, ())


def test_群を分け2本比較を除く() -> None:
    maker, viewer = single("a", 1), single("a", 5, group=Group.VIEWER)
    pair = Pair(maker.who, Key(Kind.PAIR, "p", False), SEEN, ("a", "b"), 1)
    assert calibration.of_group([maker, viewer, pair], Group.CREATOR) == (maker,)
    assert calibration.of_group([maker, viewer, pair], Group.VIEWER) == (viewer,)


def test_明らかな例を外した評価者を除き明らかな例は票に残さない() -> None:
    gold = {"g": Verdict.GOOD, "h": Verdict.BAD}
    right = [single("g", 3, "r1"), single("h", 2, "r1"), single("a", 1, "r1")]
    wrong = [single("g", 5, "r2"), single("h", 3, "r2"), single("a", 1, "r2")]
    unsure = [single("g", None, "r3"), single("a", 1, "r3")]
    again = [single("g", 4, "r4"), single("g", 1, "r4", repeat=True), single("a", 1, "r4")]
    never = [single("a", 5, "r5")]
    given = [*right, *wrong, *unsure, *again, *never]
    found = calibration.screen(given, gold, 0)
    assert found.kept == (right[-1], never[0])
    assert found.excluded == ("r2", "r3", "r4")
    assert found.unchecked == ("r5",)
    assert calibration.screen(given, gold, 1).excluded == ()


def test_票は初回だけを2値にし同じ人の2票は拒む() -> None:
    given = [single("a", 2, "r1"), single("a", 5, "r1", repeat=True), single("a", 3, "r2"), single("b", None, "r1")]
    assert calibration.panel(given) == {"a": {"r1": 1, "r2": 0}, "b": {"r1": None}}
    with pytest.raises(Rejected, match=r"評価者 r1 が動画 a に 2 回答えている。直し方: "):
        calibration.panel([given[0], single("a", 2, "r1", session="s02")])


@pytest.mark.parametrize(
    ("votes", "half", "two_thirds"),
    [
        ([1, 1, 0], 1, 1),
        ([0, 0, 1], 0, 0),
        ([1, 1, 1, 0, 0], 1, None),
        ([0, 0, 0, 1, 1], 0, None),
        ([1, 0], None, None),
        ([1, None, None], 1, 1),
        ([None, None], None, None),
        ([], None, None),
    ],
)
def test_多数決は判定不能を除いた票の過半か3分の2で決める(
    votes: list[int | None], half: int | None, two_thirds: int | None
) -> None:
    assert calibration.majority(votes, Rule.HALF) == half
    assert calibration.majority(votes, Rule.TWO_THIRDS) == two_thirds


def test_割れた動画を再レビューの率に数え票の無い動画と分ける() -> None:
    found = calibration.consensus(
        {
            "c": {"r1": 1, "r2": 0},
            "a": {"r1": 1, "r2": 1},
            "d": {"r1": None},
            "b": {"r1": 0},
            "e": {"r1": 0, "r2": None},
        },
        Rule.HALF,
    )
    assert found == Consensus({"a": 1, "b": 0, "e": 0}, ("c",), ("d",))
    assert found.review_rate == 0.25
    assert Consensus({}, (), ("d",)).review_rate is None


def test_評価者1人と残りの多数決のカッパの中央値を出す() -> None:
    votes = {
        "a": {"r1": 1, "r2": 1, "r3": 1, "r4": None},
        "b": {"r1": 1, "r2": 1, "r3": 0, "r4": None},
        "c": {"r1": 0, "r2": 0, "r3": 0, "r4": None},
        "d": {"r1": 0, "r2": 0, "r3": 0, "r4": None},
        "e": {"r1": 1, "r2": 0, "r4": None},
    }
    found = calibration.humans(votes, Rule.HALF)
    assert found.kappas == {"r1": 1.0, "r2": 1.0, "r3": 0.5, "r4": None}
    assert found.human_kappa_median == 1.0
    assert found.alpha == pytest.approx(stats.alpha([[1, 1, 1], [1, 1, 0], [0, 0, 0], [0, 0, 0], [1, 0]]))
    assert calibration.humans({}, Rule.HALF).human_kappa_median is None


def test_体と動きの両方が報告の側の動画だけを報告し片方だけの動画は使わない() -> None:
    found = calibration.divide(grid(2, 2), {"b0"}, {"m1"})
    assert [(item.origin.body, item.origin.motion) for item in found.report] == [("b0", "m1")]
    assert [(item.origin.body, item.origin.motion) for item in found.tuning] == [("b1", "m0")]
    assert [(item.origin.body, item.origin.motion) for item in found.unused] == [("b0", "m0"), ("b1", "m1")]


@pytest.mark.parametrize("count", [2, 3, 20])
def test_交差検証は体も動きもまたがせず全部の動画を1回ずつ検証に使う(count: int) -> None:
    videos = grid(7, 4)
    found = calibration.folds(videos, count, 1)
    assert len(found) == min(count, 7) * min(count, 4)
    assert sorted(item.video_id for fold in found for item in fold.test) == [item.video_id for item in videos]
    for fold in found:
        assert fold.train
        assert {item.origin.body for item in fold.train}.isdisjoint(item.origin.body for item in fold.test)
        assert {item.origin.motion for item in fold.train}.isdisjoint(item.origin.motion for item in fold.test)
    assert calibration.folds(videos[::-1], count, 1)[0].test == found[0].test[::-1]
    assert [fold.test for fold in calibration.folds(videos, count, 2)] != [fold.test for fold in found]


def test_検証の側に動画の無い分け方は飛ばす() -> None:
    videos = (secret("a", "b0", "m0"), secret("b", "b1", "m1"))
    assert [(fold.train, fold.test) for fold in calibration.folds(videos, 2, 0)] in (
        [((videos[0],), (videos[1],)), ((videos[1],), (videos[0],))],
        [((videos[1],), (videos[0],)), ((videos[0],), (videos[1],))],
    )


@pytest.mark.parametrize(("size", "count", "what"), [((1, 4), 3, "体"), ((4, 1), 3, "動き"), ((4, 4), 1, "体")])
def test_系統が1つなら交差検証に分けない(size: tuple[int, int], count: int, what: str) -> None:
    with pytest.raises(Rejected, match=f"{what}の系統を交差検証に分けられない.*直し方: "):
        calibration.folds(grid(*size), count, 0)


def test_低いほど悪い指標は線以下を不良にし測れない値は判定しない() -> None:
    videos = [secret(name, "b", "m", sway=value) for name, value in (("a", 1.0), ("b", 2.0), ("c", 4.0), ("d", None))]
    line = calibration.fitted(videos, {"a": 1, "b": 1, "c": 0, "d": 0}, SWAY, 1.5)
    assert line == 3.0
    assert [calibration.called(item, SWAY, line) for item in videos] == [1, 1, 0, None]
    assert calibration.called(secret("e", "b", "m", sway=3.0), SWAY, line) == 1
    assert calibration.called(secret("e", "b", "m", dent=3.0), DENT, 3.0) == 1
    assert calibration.called(videos[0], SWAY, None) is None
    assert calibration.fitted(videos[:2], {"a": 1, "b": 1}, SWAY, 1.5) is None
    with pytest.raises(Rejected, match=r"動画 a に指標 dent が無い。直し方: "):
        calibration.called(videos[0], DENT, 1.0)


def test_未見の予測は同じ系統の正解を見ずに決める() -> None:
    videos = tuple(
        secret(f"{body}{motion}", f"b{body}", f"m{motion}", dent=float(body * 10 + motion % 2))
        for body in range(2)
        for motion in range(4)
    )
    labels = {item.video_id: int(item.video_id[1]) % 2 for item in videos}
    plan = replace(PLAN, folds=2)
    found = calibration.unseen(videos, labels, DENT, plan)
    lines = {
        item.video_id: calibration.fitted(fold.train, labels, DENT, plan.miss_weight)
        for fold in calibration.folds(videos, 2, 0)
        for item in fold.test
    }
    assert {line for line in lines.values() if line is not None} <= {0.5, 10.5}
    for item, guess in zip(videos, found, strict=True):
        line = lines[item.video_id]
        assert line != (0.5 if item.origin.body == "b0" else 10.5)
        assert guess == (None if line is None else int(item.origin.body == "b1"))


def test_正しい指標だけを人どうしの一致と比べて採用し総合の判定を作る() -> None:
    found = calibration.calibrate(answers(VIDEOS), KEY, PLAN)
    assert (len(found.division.tuning), len(found.division.report), len(found.division.unused)) == (24, 24, 48)
    dent, sway, noise = found.metrics
    assert [item.adopted for item in found.metrics] == [True, True, False]
    assert dent.line is not None and 0.5 < dent.line < 1.0
    assert sway.line is not None and 2.0 < sway.line < 2.5
    assert dent.report.confusion == Confusion(12, 0, 0, 12)
    assert dent.tuning.confusion == Confusion(12, 0, 0, 12)
    assert dent.report.measures[Measure.KAPPA].low == 1.0
    median = found.humans.human_kappa_median
    assert median is not None and 0.6 < median < 1.0
    low = noise.report.measures[Measure.KAPPA].low
    assert low is not None and low < median
    assert found.combined is not None
    assert found.combined.names == ("dent", "sway")
    assert found.combined.report.confusion == Confusion(12, 0, 0, 12)
    assert calibration.calibrate(answers(VIDEOS), KEY, PLAN) == found


def test_採用は区間の下端が人の値と同じなら認め区間か人の値が無ければ認めない() -> None:
    report = calibration.calibrate(answers(VIDEOS), KEY, PLAN).metrics[0].report
    assert calibration.adopted(report, 1.0)
    assert not calibration.adopted(report, 1.01)
    assert not calibration.adopted(report, None)
    blind = stats.evaluate([1, 0], [1, 0], (["a", "a"], ["m", "n"]), PLAN.resampling)
    assert not calibration.adopted(blind, 0.1)


def test_採用した指標が無ければ総合の判定を作らない() -> None:
    found = calibration.calibrate(answers(VIDEOS), KEY, replace(PLAN, metrics=(NOISE,)))
    assert found.combined is None
    division = found.division
    assert calibration.combine([DENT], division, dict.fromkeys(found.consensus.labels, 1), PLAN) is None


def test_採用した指標のどれかが測れない動画は総合でも判定しない() -> None:
    hole = next(item for item in VIDEOS if item.origin.body == "b0" and item.origin.motion == "m0")
    emptied = replace(hole, origin=replace(hole.origin, metrics={**hole.origin.metrics, "sway": None}))
    key = SecretKey(0, tuple(emptied if item is hole else item for item in VIDEOS), ())
    found = calibration.calibrate(answers(VIDEOS), key, PLAN)
    assert found.metrics[0].report.confusion.undecided == 0
    assert found.metrics[1].report.confusion.undecided == 1
    assert found.combined is not None
    assert found.combined.report.confusion == Confusion(12, 0, 0, 11, 1)
    assert calibration.overall(found.combined.model, emptied, (DENT, SWAY)) is None


def test_人どうしの一致は報告する組の票だけで出し合わせる組の割れた動画を混ぜない() -> None:
    given = answers(VIDEOS)
    before = calibration.calibrate(given, KEY, PLAN)
    name = before.division.tuning[0].video_id
    split = {"r0": None, "r1": 1, "r2": 1, "r3": 5, "r4": 5}
    changed = [
        replace(answer, score=split[answer.who.rater_id]) if answer.key.item_id == name else answer for answer in given
    ]
    after = calibration.calibrate(changed, KEY, PLAN)
    assert after.consensus.split == (name,)
    assert len(after.division.tuning) == 23
    assert after.humans == before.humans


def test_対応表に無い動画と報告する組が空の計画は拒む() -> None:
    with pytest.raises(Rejected, match=r"対応表に無い動画への回答がある: zz。直し方: "):
        calibration.calibrate([single("zz", 3)], KEY, PLAN)
    with pytest.raises(Rejected, match=r"報告する組に、多数決の決まった動画が無い。直し方: "):
        calibration.calibrate(answers(VIDEOS), KEY, replace(PLAN, report_bodies=frozenset({"typo"})))


def test_盲検の組み立てから回答の記録を経てしきい値までつながる(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    video.write_bytes(b"movie")
    golds = [Origin(f"gold-{side.value}", "g", "g", "v", {}, side) for side in (Verdict.GOOD, Verdict.BAD)]
    materials = [Material(origin, video) for origin in (*(item.origin for item in VIDEOS), *golds)]
    bundle.build(materials, [], 11, tmp_path / "set", tmp_path / "key.json")
    key = bundle.load_key(tmp_path / "key.json")
    blind = {item.origin.run_id: item.video_id for item in key.videos}
    log = tmp_path / "answers.jsonl"
    for answer in answers(VIDEOS):
        named = Key(Kind.SINGLE, blind[f"run-{answer.key.item_id}"], False)
        record.append(log, replace(answer, key=named))
    for index in range(5):
        record.append(log, single(blind["gold-good"], 5, f"r{index}"))
        record.append(log, single(blind["gold-bad"], 1, f"r{index}"))
    record.append(log, single(blind["gold-bad"], 5, "r99"))
    record.append(log, single(blind["run-00000000"], 1, "r99"))
    found = calibration.calibrate(record.read(log), key, PLAN)
    assert found.screening.excluded == ("r99",)
    assert found.screening.unchecked == ()
    assert len(found.consensus.labels) == 96
    assert [item.adopted for item in found.metrics] == [True, True, False]
    assert found.metrics[0].line == calibration.calibrate(answers(VIDEOS), KEY, PLAN).metrics[0].line
