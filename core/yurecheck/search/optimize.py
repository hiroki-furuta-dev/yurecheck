import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from yurecheck.search import evaluate, knobs
from yurecheck.search.evaluate import Gather, Judged, Limits, Reading
from yurecheck.search.knobs import Knob, Setting, Space
from yurecheck.trace.manifest import Rejected

CROSSOVER_CHANCE = 0.9
CROSSOVER_SPREAD = 5.0
MUTATION_SPREAD = 10.0
ATTEMPTS = 8

Evaluator = Callable[[Mapping[str, float]], Sequence[Reading]]


@dataclass(frozen=True)
class Problem:
    space: Space
    measure: Evaluator
    limits: Limits
    conditions: int = 1
    gather: Gather = evaluate.worst

    def __post_init__(self) -> None:
        if self.conditions < 1:
            raise Rejected(f"条件の数 {self.conditions} が 1 以上でない。直し方: 1候補を評価する条件の数を書く")


@dataclass(frozen=True)
class Plan:
    budget: int
    seed: int
    population: int = 20

    def __post_init__(self) -> None:
        if self.budget < 1 or self.population < 2:
            raise Rejected(
                f"予算 {self.budget} か集団の大きさ {self.population} が小さすぎる。"
                "直し方: 予算は 1 以上、集団は 2 以上にする"
            )


@dataclass(frozen=True)
class Trial:
    number: int
    setting: Setting
    judged: Judged | None
    failure: str

    @property
    def feasible(self) -> bool:
        return self.judged is not None and self.judged.feasible


@dataclass(frozen=True)
class Outcome:
    trials: tuple[Trial, ...]
    duplicates: int
    feasible_rate: float
    front: tuple[Trial, ...]
    best: Trial | None


Search = Callable[[Problem, Plan], Outcome]


@dataclass
class Book:
    problem: Problem
    budget: int
    trials: list[Trial] = field(default_factory=list[Trial])
    seen: set[str] = field(default_factory=set[str])
    duplicates: int = 0

    def full(self) -> bool:
        return len(self.trials) >= self.budget or len(self.seen) == knobs.size(self.problem.space)

    def offer(self, values: Sequence[float]) -> bool:
        space = self.problem.space
        name = knobs.key(space, values)
        if name in self.seen:
            self.duplicates += 1
            return False
        self.seen.add(name)
        setting = knobs.rounded(space, values)
        try:
            found, failure = scored(self.problem, setting), ""
        except Rejected as error:
            found, failure = None, str(error)
        self.trials.append(Trial(len(self.trials), setting, found, failure))
        return True


def scored(problem: Problem, setting: Setting) -> Judged:
    readings = problem.measure(knobs.named(problem.space, setting))
    if len(readings) != problem.conditions:
        raise Rejected(
            f"評価した条件が {len(readings)} 個で、決めた {problem.conditions} 個と違う。"
            "直し方: 全部の候補を同じ条件で評価し、測れない条件があれば候補ごと失敗にする"
        )
    score = evaluate.gathered(readings, problem.gather)
    return evaluate.judged(score, knobs.change_ratio(problem.space, setting).rms, problem.limits)


def drawn(space: Space, chance: random.Random) -> Setting:
    found: list[float] = []
    for knob in space.knobs:
        steps = knobs.grid(knob)
        found.append(
            chance.uniform(knob.low, knob.high)
            if steps is None
            else knobs.at(knob, steps[0], chance.randrange(steps[1]))
        )
    return tuple(found)


def explore(book: Book, chance: random.Random, count: int) -> None:
    while len(book.trials) < count and not book.full():
        book.offer(drawn(book.problem.space, chance))


def beats(first: Trial, second: Trial) -> bool:
    if first.judged is None or second.judged is None:
        return first.judged is not None
    return evaluate.dominates(first.judged, second.judged)


def ranked(trials: Sequence[Trial]) -> list[list[Trial]]:
    left = list(trials)
    fronts: list[list[Trial]] = []
    while left:
        front = [one for one in left if not any(beats(other, one) for other in left)]
        fronts.append(front)
        taken = {one.number for one in front}
        left = [one for one in left if one.number not in taken]
    return fronts


def crowding(front: Sequence[Trial]) -> dict[int, float]:
    room = dict.fromkeys((one.number for one in front), 0.0)
    for axis in range(3):
        placed = sorted((one.judged.objectives[axis], one.number) for one in front if one.judged is not None)
        if not placed or placed[0][0] == placed[-1][0]:
            continue
        width = placed[-1][0] - placed[0][0]
        room[placed[0][1]] = room[placed[-1][1]] = math.inf
        for (before, _), (_, number), (after, _) in zip(placed, placed[1:], placed[2:], strict=False):
            room[number] += (after - before) / width
    return room


def ordered(trials: Sequence[Trial]) -> list[Trial]:
    found: list[Trial] = []
    for front in ranked(trials):
        room = crowding(front)
        found.extend(sorted(front, key=lambda one: (-room[one.number], one.number)))
    return found


def crossed(first: float, second: float, chance: random.Random) -> float:
    draw = chance.random()
    power = 1.0 / (CROSSOVER_SPREAD + 1.0)
    spread = math.pow(2.0 * draw, power) if draw < 0.5 else math.pow(0.5 / (1.0 - draw), power)
    return 0.5 * ((1.0 + spread) * first + (1.0 - spread) * second)


def mutated(knob: Knob, value: float, chance: random.Random) -> float:
    draw = chance.random()
    power = 1.0 / (MUTATION_SPREAD + 1.0)
    ratio = math.pow(2.0 * draw, power) - 1.0 if draw < 0.5 else 1.0 - math.pow(2.0 * (1.0 - draw), power)
    moved = ratio * (knob.high - knob.low)
    return value + (moved if knob.step is None else math.copysign(max(knob.step, abs(moved)), moved))


def child(space: Space, parents: Sequence[Trial], chance: random.Random) -> Setting:
    count = len(parents)
    first, second = (
        parents[min(chance.randrange(count), chance.randrange(count))].setting,
        parents[min(chance.randrange(count), chance.randrange(count))].setting,
    )
    mixing = chance.random() < CROSSOVER_CHANCE
    found: list[float] = []
    for knob, own, other in zip(space.knobs, first, second, strict=True):
        near, far = (own, other) if chance.random() < 0.5 else (other, own)
        value = crossed(near, far, chance) if mixing else own
        if chance.random() * len(space.knobs) < 1.0:
            value = mutated(knob, value, chance)
        found.append(min(knob.high, max(knob.low, value)))
    return tuple(found)


def breed(book: Book, parents: Sequence[Trial], chance: random.Random) -> None:
    for _ in range(ATTEMPTS):
        if book.offer(child(book.problem.space, parents, chance)):
            return
    explore(book, chance, len(book.trials) + 1)


def outcome(book: Book) -> Outcome:
    trials = tuple(book.trials)
    allowed = [(one, one.judged) for one in trials if one.judged is not None and one.judged.feasible]
    front = tuple(one for one, own in allowed if not any(evaluate.dominates(other, own) for _, other in allowed))
    best = evaluate.chosen([own for _, own in allowed])
    return Outcome(
        trials,
        book.duplicates,
        len(allowed) / len(trials),
        front,
        None if best is None else allowed[best][0],
    )


def opened(problem: Problem, plan: Plan) -> Book:
    book = Book(problem, plan.budget)
    book.offer(knobs.original(problem.space))
    return book


def scattered(problem: Problem, plan: Plan) -> Outcome:
    book = opened(problem, plan)
    explore(book, random.Random(plan.seed), plan.budget)
    return outcome(book)


def nsga2(problem: Problem, plan: Plan) -> Outcome:
    book, chance = opened(problem, plan), random.Random(plan.seed)
    explore(book, chance, plan.population)
    parents = ordered(book.trials)
    while not book.full():
        born = len(book.trials)
        while len(book.trials) < born + plan.population and not book.full():
            breed(book, parents, chance)
        parents = ordered([*parents, *book.trials[born:]])[: plan.population]
    return outcome(book)
