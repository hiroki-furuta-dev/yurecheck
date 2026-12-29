from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from yurecheck.rating.record import Answer, Pair, Single
from yurecheck.trace.manifest import Rejected

WORST_GOOD = 3


class Verdict(Enum):
    GOOD = "good"
    BAD = "bad"
    UNDECIDED = "undecided"


@dataclass(frozen=True)
class Counts:
    good: int = 0
    bad: int = 0
    undecided: int = 0

    def plus(self, verdict: Verdict) -> "Counts":
        return Counts(
            self.good + int(verdict is Verdict.GOOD),
            self.bad + int(verdict is Verdict.BAD),
            self.undecided + int(verdict is Verdict.UNDECIDED),
        )


@dataclass(frozen=True)
class Agreement:
    compared: int
    same_score: int
    same_verdict: int
    undecided: int

    @property
    def score_rate(self) -> float | None:
        return self.same_score / self.compared if self.compared else None

    @property
    def verdict_rate(self) -> float | None:
        return self.same_verdict / self.compared if self.compared else None


def verdict(score: int | None) -> Verdict:
    if score is None:
        return Verdict.UNDECIDED
    return Verdict.GOOD if score >= WORST_GOOD else Verdict.BAD


def by_video(answers: Iterable[Answer]) -> Mapping[str, Counts]:
    found: dict[str, Counts] = {}
    for answer in answers:
        if isinstance(answer, Single) and not answer.key.repeat:
            name = answer.key.item_id
            found[name] = found.get(name, Counts()).plus(verdict(answer.score))
    return found


def self_agreement(answers: Iterable[Answer]) -> Agreement:
    singles = [answer for answer in answers if isinstance(answer, Single)]
    first = {(answer.who, answer.key.item_id): answer.score for answer in singles if not answer.key.repeat}
    both = [
        (first[answer.who, answer.key.item_id], answer.score)
        for answer in singles
        if answer.key.repeat and (answer.who, answer.key.item_id) in first
    ]
    decided = [(before, after) for before, after in both if before is not None and after is not None]
    return Agreement(
        len(decided),
        sum(before == after for before, after in decided),
        sum(verdict(before) is verdict(after) for before, after in decided),
        len(both) - len(decided),
    )


def leaning(answer: Pair, video_id: str) -> int | None:
    if video_id not in answer.shown:
        raise Rejected(f"組 {answer.key.item_id} に出していない動画: {video_id}。直し方: shown にある動画の ID を渡す")
    if answer.choice is None:
        return None
    return answer.choice if answer.shown[1] == video_id else -answer.choice
