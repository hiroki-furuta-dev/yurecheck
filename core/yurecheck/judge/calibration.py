import random
import statistics
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from yurecheck.ext import stats
from yurecheck.ext.stats import Evaluation, Logistic, Measure, Resampling
from yurecheck.rating import tally
from yurecheck.rating.bundle import Secret, SecretKey
from yurecheck.rating.record import Answer, Group, Single
from yurecheck.rating.tally import Verdict
from yurecheck.trace.manifest import Rejected

BAD = 1
GOOD = 0
LABELS = {Verdict.BAD: BAD, Verdict.GOOD: GOOD, Verdict.UNDECIDED: None}
BAD_LINE = 0.5
FEWEST_GROUPS = 2

type Panel = Mapping[str, Mapping[str, int | None]]


class Rule(Enum):
    HALF = "half"
    TWO_THIRDS = "two-thirds"


@dataclass(frozen=True)
class Metric:
    name: str
    higher_is_worse: bool = True


@dataclass(frozen=True)
class Plan:
    metrics: tuple[Metric, ...]
    report_bodies: frozenset[str]
    report_motions: frozenset[str]
    group: Group = Group.CREATOR
    rule: Rule = Rule.HALF
    gold_misses_allowed: int = 0
    miss_weight: float = 1.5
    folds: int = 5
    ridge: float = 1.0
    resamples: int = 2000
    seed: int = 0

    @property
    def resampling(self) -> Resampling:
        return Resampling(self.resamples, self.seed)


@dataclass(frozen=True)
class Screening:
    kept: tuple[Single, ...]
    excluded: tuple[str, ...]
    unchecked: tuple[str, ...]


@dataclass(frozen=True)
class Consensus:
    labels: Mapping[str, int]
    split: tuple[str, ...]
    unjudged: tuple[str, ...]

    @property
    def review_rate(self) -> float | None:
        judged = len(self.labels) + len(self.split)
        return len(self.split) / judged if judged else None


@dataclass(frozen=True)
class Humans:
    alpha: float | None
    kappas: Mapping[str, float | None]
    human_kappa_median: float | None


@dataclass(frozen=True)
class Division:
    tuning: tuple[Secret, ...]
    report: tuple[Secret, ...]
    unused: tuple[Secret, ...]


@dataclass(frozen=True)
class Fold:
    train: tuple[Secret, ...]
    test: tuple[Secret, ...]


@dataclass(frozen=True)
class MetricResult:
    metric: Metric
    line: float | None
    tuning: Evaluation
    report: Evaluation
    adopted: bool


@dataclass(frozen=True)
class Combined:
    names: tuple[str, ...]
    model: Logistic
    report: Evaluation


@dataclass(frozen=True)
class Calibration:
    screening: Screening
    consensus: Consensus
    humans: Humans
    division: Division
    metrics: tuple[MetricResult, ...]
    combined: Combined | None


def of_group(answers: Iterable[Answer], group: Group) -> tuple[Single, ...]:
    return tuple(answer for answer in answers if isinstance(answer, Single) and answer.who.group is group)


def screen(singles: Sequence[Single], gold: Mapping[str, Verdict], allowed: int) -> Screening:
    missed = {answer.who.rater_id: 0 for answer in singles if answer.key.item_id in gold}
    for answer in singles:
        name = answer.key.item_id
        if name in gold and tally.verdict(answer.score) is not gold[name]:
            missed[answer.who.rater_id] += 1
    excluded = tuple(sorted(rater for rater, count in missed.items() if count > allowed))
    return Screening(
        tuple(answer for answer in singles if answer.who.rater_id not in excluded and answer.key.item_id not in gold),
        excluded,
        tuple(sorted({answer.who.rater_id for answer in singles} - set(missed))),
    )


def panel(singles: Iterable[Single]) -> Panel:
    found: dict[str, dict[str, int | None]] = {}
    for answer in singles:
        if answer.key.repeat:
            continue
        votes = found.setdefault(answer.key.item_id, {})
        if answer.who.rater_id in votes:
            raise Rejected(
                f"評価者 {answer.who.rater_id} が動画 {answer.key.item_id} に 2 回答えている。"
                "直し方: 1 人 1 票になるように、使うセッションを 1 つにする"
            )
        votes[answer.who.rater_id] = LABELS[tally.verdict(answer.score)]
    return found


def majority(votes: Iterable[int | None], rule: Rule) -> int | None:
    decided = [vote for vote in votes if vote is not None]
    for label in (BAD, GOOD):
        count = decided.count(label)
        enough = count * 3 >= len(decided) * 2 if rule is Rule.TWO_THIRDS else count * 2 > len(decided)
        if count and enough:
            return label
    return None


def consensus(votes: Panel, rule: Rule) -> Consensus:
    labels = {name: majority(given.values(), rule) for name, given in sorted(votes.items())}
    open_ = [name for name, label in labels.items() if label is None]
    judged = {name for name in open_ if any(vote is not None for vote in votes[name].values())}
    return Consensus(
        {name: label for name, label in labels.items() if label is not None},
        tuple(name for name in open_ if name in judged),
        tuple(name for name in open_ if name not in judged),
    )


def against_rest(votes: Panel, rater: str, rule: Rule) -> float | None:
    own: list[int] = []
    rest: list[int] = []
    for name in consensus(votes, rule).labels:
        given = votes[name]
        vote = given.get(rater)
        others = majority((value for other, value in given.items() if other != rater), rule)
        if vote is not None and others is not None:
            own.append(vote)
            rest.append(others)
    return stats.kappa(rest, own)


def humans(votes: Panel, rule: Rule) -> Humans:
    raters = sorted({rater for given in votes.values() for rater in given})
    kappas = {rater: against_rest(votes, rater, rule) for rater in raters}
    known = [value for value in kappas.values() if value is not None]
    return Humans(
        stats.alpha([list(given.values()) for given in votes.values()]),
        kappas,
        statistics.median(known) if known else None,
    )


def divide(videos: Iterable[Secret], bodies: Collection[str], motions: Collection[str]) -> Division:
    tuning: list[Secret] = []
    report: list[Secret] = []
    unused: list[Secret] = []
    for item in videos:
        held = (item.origin.body in bodies, item.origin.motion in motions)
        (report if all(held) else unused if any(held) else tuning).append(item)
    return Division(tuple(tuning), tuple(report), tuple(unused))


def labelled(videos: Iterable[Secret], labels: Mapping[str, int]) -> tuple[Secret, ...]:
    return tuple(item for item in videos if item.video_id in labels)


def parts(names: Iterable[str], count: int, seed: int, what: str) -> tuple[frozenset[str], ...]:
    order = sorted(set(names))
    if min(count, len(order)) < FEWEST_GROUPS:
        raise Rejected(
            f"{what}の系統を交差検証に分けられない: 系統 {len(order)} 個を {count} 個に分ける。"
            f"直し方: 合わせる組の{what}の系統と、分ける数を {FEWEST_GROUPS} 以上にする"
        )
    random.Random(seed).shuffle(order)
    return tuple(frozenset(order[start::count]) for start in range(min(count, len(order))))


def folds(videos: Sequence[Secret], count: int, seed: int) -> tuple[Fold, ...]:
    bodies = parts((item.origin.body for item in videos), count, seed, "体")
    motions = parts((item.origin.motion for item in videos), count, seed, "動き")
    divided = [divide(videos, some, others) for some in bodies for others in motions]
    return tuple(Fold(found.tuning, found.report) for found in divided if found.report)


def reading(item: Secret, metric: Metric) -> float | None:
    if metric.name not in item.origin.metrics:
        raise Rejected(
            f"動画 {item.video_id} に指標 {metric.name} が無い。直し方: 対応表に値を書き、測れなかった値は null で書く"
        )
    value = item.origin.metrics[metric.name]
    return value if value is None or metric.higher_is_worse else -value


def fitted(videos: Iterable[Secret], labels: Mapping[str, int], metric: Metric, miss_weight: float) -> float | None:
    values: list[float] = []
    truth: list[int] = []
    for item in videos:
        value = reading(item, metric)
        if value is not None:
            values.append(value)
            truth.append(labels[item.video_id])
    line = stats.best_line(values, truth, miss_weight)
    if line is None:
        return None
    return line.value if metric.higher_is_worse else -line.value


def called(item: Secret, metric: Metric, line: float | None) -> int | None:
    value = reading(item, metric)
    if value is None or line is None:
        return None
    return int(value >= (line if metric.higher_is_worse else -line))


def unseen(videos: Sequence[Secret], labels: Mapping[str, int], metric: Metric, plan: Plan) -> tuple[int | None, ...]:
    found: dict[str, int | None] = {}
    for fold in folds(videos, plan.folds, plan.seed):
        line = fitted(fold.train, labels, metric, plan.miss_weight)
        found.update({item.video_id: called(item, metric, line) for item in fold.test})
    return tuple(found[item.video_id] for item in videos)


def scored(
    videos: Sequence[Secret], labels: Mapping[str, int], predicted: Sequence[int | None], resampling: Resampling
) -> Evaluation:
    crossed = [item.origin.body for item in videos], [item.origin.motion for item in videos]
    return stats.evaluate([labels[item.video_id] for item in videos], predicted, crossed, resampling)


def adopted(report: Evaluation, human_kappa_median: float | None) -> bool:
    low = report.measures[Measure.KAPPA].low
    return low is not None and human_kappa_median is not None and low >= human_kappa_median


def judged(
    metric: Metric, division: Division, labels: Mapping[str, int], human_kappa_median: float | None, plan: Plan
) -> MetricResult:
    line = fitted(division.tuning, labels, metric, plan.miss_weight)
    report = scored(division.report, labels, [called(item, metric, line) for item in division.report], plan.resampling)
    return MetricResult(
        metric,
        line,
        scored(division.tuning, labels, unseen(division.tuning, labels, metric, plan), plan.resampling),
        report,
        adopted(report, human_kappa_median),
    )


def features(item: Secret, metrics: Sequence[Metric]) -> tuple[float, ...] | None:
    values = [reading(item, metric) for metric in metrics]
    known = tuple(value for value in values if value is not None)
    return known if len(known) == len(values) else None


def overall(model: Logistic, item: Secret, metrics: Sequence[Metric]) -> int | None:
    row = features(item, metrics)
    return None if row is None else int(stats.probabilities(model, [row])[0] >= BAD_LINE)


def combine(metrics: Sequence[Metric], division: Division, labels: Mapping[str, int], plan: Plan) -> Combined | None:
    rows = [(features(item, metrics), labels[item.video_id]) for item in division.tuning]
    whole = [(row, label) for row, label in rows if row is not None]
    if not metrics:
        return None
    model = stats.logistic([row for row, _ in whole], [label for _, label in whole], plan.ridge)
    if model is None:
        return None
    predicted = [overall(model, item, metrics) for item in division.report]
    return Combined(
        tuple(metric.name for metric in metrics), model, scored(division.report, labels, predicted, plan.resampling)
    )


def calibrate(answers: Iterable[Answer], key: SecretKey, plan: Plan) -> Calibration:
    singles = of_group(answers, plan.group)
    strangers = sorted({answer.key.item_id for answer in singles} - {item.video_id for item in key.videos})
    if strangers:
        raise Rejected(
            f"対応表に無い動画への回答がある: {', '.join(strangers)}。直し方: 回答を集めた評価の対応表を渡す"
        )
    gold = {item.video_id: item.origin.gold for item in key.videos if item.origin.gold is not None}
    screening = screen(singles, gold, plan.gold_misses_allowed)
    votes = panel(screening.kept)
    agreed = consensus(votes, plan.rule)
    rated = divide([item for item in key.videos if item.video_id in votes], plan.report_bodies, plan.report_motions)
    division = Division(
        labelled(rated.tuning, agreed.labels),
        labelled(rated.report, agreed.labels),
        labelled(rated.unused, agreed.labels),
    )
    if not division.report:
        raise Rejected(
            "報告する組に、多数決の決まった動画が無い。"
            "直し方: report_bodies と report_motions に、対応表にある体と動きの系統を書く"
        )
    people = humans({item.video_id: votes[item.video_id] for item in rated.report}, plan.rule)
    results = tuple(judged(metric, division, agreed.labels, people.human_kappa_median, plan) for metric in plan.metrics)
    return Calibration(
        screening,
        agreed,
        people,
        division,
        results,
        combine([found.metric for found in results if found.adopted], division, agreed.labels, plan),
    )
