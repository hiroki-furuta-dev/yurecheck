import argparse
import hashlib
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from yurecheck.assets import avatar, casing, clips, swinging
from yurecheck.assets.avatar import Avatar, Hit, Strand
from yurecheck.assets.casing import Cover
from yurecheck.assets.clips import Clip
from yurecheck.assets.shell import Triangle
from yurecheck.engine import denting, preview, swaying
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Floats, Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import breaking, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import lifting, penetration
from yurecheck.metrics import swaying as sway
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Chain, Joint, Rigid, Sphere
from yurecheck.search import evaluate, knobs, optimize, sensitivity
from yurecheck.search.evaluate import Limits, Reading
from yurecheck.search.knobs import Knob, Setting, Space, Timing
from yurecheck.search.optimize import Outcome, Plan, Problem
from yurecheck.trace.canonical import Vector, cross
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

SCHEMA = "yurecheck.tuning/1.0.0"
WHOLE = "全部の鎖"
STIFFNESS = "stiffness_scale"
DRAG = "drag_force"
GRAVITY = "gravity_power_scale"
HIT = "hit_radius_scale"
COLLIDER = "colliders.radius_scale"
STILL = 1e-4
MIN_SWING = 0.5
MAX_SWING = 2.0
MAX_LIFT = 0.1
MAX_CHANGE = 0.5
MIN_COVERAGE = 0.5
MOTIONS = ("head_turn", "step_stop")
EXPLAINED = "NSGA-II"
SEARCHES: Mapping[str, optimize.Search] = {EXPLAINED: optimize.nsga2, "乱択": optimize.scattered}


@dataclass(frozen=True)
class Group:
    name: str
    strands: tuple[int, ...]


@dataclass(frozen=True)
class Sampling:
    every: int = 10
    idle_every: int = 30

    def __post_init__(self) -> None:
        if min(self.every, self.idle_every) < 1:
            raise Rejected(f"測る間隔 {self.every}、{self.idle_every} に正でない数がある。直し方: 1 以上の整数で書く")


def pairs[A, B](first: Sequence[A], second: Sequence[B]) -> list[tuple[A, B]]:
    return list(zip(first, second, strict=True))


def reach(strand: Strand) -> float:
    return math.fsum(math.hypot(*joint.translation) for joint in strand.chain.joints[1:])


def grouped(found: Avatar, wanted: Sequence[str] = ()) -> tuple[Group, ...]:
    swaying_ = {number: strand.name for number, strand in enumerate(found.strands) if reach(strand) > 0.0}
    groups = tuple(
        Group(text or WHOLE, tuple(number for number, name in swaying_.items() if text in name))
        for text in (wanted or ("",))
    )
    for group in groups:
        if not group.strands:
            raise Rejected(
                f"{group.name} に当たる、長さのある揺れの鎖が無い。"
                f"直し方: 次の名前の一部を書く: {', '.join(dict.fromkeys(swaying_.values()))}"
            )
    owned = [number for group in groups for number in group.strands]
    repeated = sorted({swaying_[number] for number in owned if owned.count(number) > 1})
    if repeated:
        raise Rejected(f"2つの組に入る鎖がある: {', '.join(repeated)}。直し方: 組の名前を、重ならないように書く")
    return groups


def moving(found: Avatar, group: Group) -> list[Joint]:
    return [joint for number in group.strands for joint in found.strands[number].chain.joints[:-1]]


def mean_drag(found: Avatar, group: Group) -> float:
    drags = [joint.drag_force for joint in moving(found, group)]
    return math.fsum(drags) / len(drags)


def touching(found: Avatar, groups: Sequence[Group]) -> frozenset[Hit]:
    return frozenset(hit for group in groups for number in group.strands for hit in found.strands[number].hits)


def label(number: int, name: str) -> str:
    return f"group{number}.{name}"


def space(found: Avatar, groups: Sequence[Group]) -> Space:
    made: list[Knob] = []

    def add(name: str, low: float, high: float, default: float, part: str, timing: Timing) -> None:
        made.append(Knob(name, low, high, "1", default, part, timing, None, name))

    for number, group in enumerate(groups):
        joints = moving(found, group)
        hitting = [
            joint
            for index in group.strands
            if found.strands[index].hits
            for joint in found.strands[index].chain.joints[:-1]
        ]
        if any(joint.stiffness != 0.0 for joint in joints):
            add(label(number, STIFFNESS), 0.25, 4.0, 1.0, group.name, Timing.NEXT_TICK)
        add(label(number, DRAG), 0.0, 1.0, mean_drag(found, group), group.name, Timing.NEXT_TICK)
        if any(joint.gravity_power != 0.0 for joint in joints):
            add(label(number, GRAVITY), 0.0, 2.0, 1.0, group.name, Timing.NEXT_TICK)
        if any(joint.hit_radius != 0.0 for joint in hitting):
            add(label(number, HIT), 0.5, 2.0, 1.0, group.name, Timing.NEXT_TICK)
    if any(hit.shape.radius != 0.0 for hit in touching(found, groups)):
        add(COLLIDER, 0.8, 1.25, 1.0, "当たり判定", Timing.REBUILD)
    return Space(tuple(made))


def tuned(strand: Strand, values: Mapping[str, float], number: int, drag: float) -> Strand:
    stiff, heavy, thick = (values.get(label(number, name), 1.0) for name in (STIFFNESS, GRAVITY, HIT))
    shift = values[label(number, DRAG)] - drag

    def changed(joint: Joint) -> Joint:
        return replace(
            joint,
            stiffness=joint.stiffness * stiff,
            drag_force=min(1.0, max(0.0, joint.drag_force + shift)),
            gravity_power=joint.gravity_power * heavy,
            hit_radius=joint.hit_radius * thick,
        )

    *joints, last = strand.chain.joints
    return replace(strand, chain=Chain((*(changed(joint) for joint in joints), last)))


def resized(hit: Hit, scale: float) -> Hit:
    return replace(hit, shape=replace(hit.shape, radius=hit.shape.radius * scale))


def applied(found: Avatar, groups: Sequence[Group], values: Mapping[str, float]) -> Avatar:
    names = {knob.name for knob in space(found, groups).knobs}
    if set(values) != names:
        raise Rejected(
            f"つまみの名前が宣言と違う: {', '.join(sorted(set(values) ^ names))}。"
            "直し方: space が作ったつまみの値を全部渡す"
        )
    strands = list(found.strands)
    for number, group in enumerate(groups):
        drag = mean_drag(found, group)
        for index in group.strands:
            strands[index] = tuned(strands[index], values, number, drag)
    shared, scale = touching(found, groups), values.get(COLLIDER, 1.0)
    return replace(
        found,
        strands=tuple(
            replace(strand, hits=tuple(resized(hit, scale) if hit in shared else hit for hit in strand.hits))
            for strand in strands
        ),
    )


def load(found: Avatar, groups: Sequence[Group]) -> float:
    strands = [found.strands[number] for group in groups for number in group.strands]
    return float(sum((len(strand.bones) - 1) * (1 + len(strand.hits)) for strand in strands))


def area(points: Sequence[Vector], face: Triangle) -> float:
    first, second, third = (points[corner] for corner in face)
    one, other = ((end[0] - first[0], end[1] - first[1], end[2] - first[2]) for end in (second, third))
    return math.hypot(*cross(one, other)) / 2.0


def driven(found: Avatar, bones: frozenset[int]) -> tuple[float, ...]:
    parts: list[Values] = [
        arrays.owned(arrays.of([float(index in bones) for index in piece.bones], "<f8"), piece.joints, piece.weights)
        for piece in found.worn
    ]
    return arrays.numbers(arrays.join(parts))


def whole(found: Avatar) -> list[Triangle]:
    faces: list[Triangle] = []
    start = 0
    for piece in found.worn:
        rows = arrays.triples(piece.triangles)
        faces.extend(casing.triangle(int(corner) + start for corner in row) for row in rows)
        start += arrays.shape(piece.points)[0]
    return faces


def mean(shares: Sequence[float], face: Triangle) -> float:
    return math.fsum(shares[corner] for corner in face) / 3.0


def clothing(found: Avatar, groups: Sequence[Group]) -> tuple[Cover, tuple[float, ...]]:
    points = casing.gathered(found, avatar.world(found, [node.rest for node in found.nodes]))
    spots, faces = casing.vectors(points), whole(found)
    owned = [frozenset(index for number in group.strands for index in found.strands[number].bones) for group in groups]
    shares = [driven(found, bones) for bones in owned]
    together = driven(found, frozenset(index for bones in owned for index in bones))
    kept = [face for face in faces if mean(together, face) > casing.SWAYING]
    coverage: list[float] = []
    for group, own in pairs(groups, shares):
        every, seen = (
            math.fsum(area(spots, face) * share for face in some if (share := mean(own, face)) > 0.0)
            for some in (faces, kept)
        )
        if not seen > 0.0:
            raise Rejected(
                f"{group.name} の鎖が動かす面が無く、貫通も浮きも測れない。直し方: 面の付いた鎖だけを、名前で選んで渡す"
            )
        coverage.append(min(1.0, seen / every))
    return casing.draped(points, kept), tuple(coverage)


def picked(count: int, every: int) -> list[int]:
    return list(range(count - 1, -1, -every))[::-1]


def spots(placed: Sequence[Sequence[Rigid]], bones: Sequence[int]) -> Values:
    return arrays.of([[list(poses[index].position) for index in bones] for poses in placed], "<f8")


@dataclass(frozen=True)
class Moves:
    failures: int
    swing: float
    flutter: float


def moves(
    strand: Strand,
    parent: int,
    placed: Sequence[Sequence[Rigid]],
    still: Sequence[Sequence[Rigid]],
    fps: int,
    height: float,
    lines: Thresholds,
) -> Moves:
    actual, rigid = spots(placed, strand.bones), spots(still, strand.bones)
    if arrays.nonfinite(actual):
        raise Rejected(
            f"層① 非有限: 鎖 {strand.name} の位置に NaN か無限大がある。直し方: 剛性と抗力を計算が安定する範囲に戻す"
        )
    places = tuple(range(len(strand.bones)))
    stretch = arrays.stretched(
        arrays.spans(actual, places[:-1], places[1:]),
        arrays.spans(rigid, places[:-1], places[1:]),
        lines.value(breaking.FLOOR),
    )
    drivers = [bone.WORLD if parent < 0 else poses[parent] for poses in still]
    axes = arrays.of([[list(row) for row in bone.affine(driver)] for driver in drivers], "<f8")
    swing, length = arrays.seen_from(axes, actual, rigid), reach(strand)
    peaks = (
        (stretch, 1.0, breaking.STRETCH_LINE),
        (arrays.lengths(swing), length, breaking.SWING_LINE),
        (arrays.moved(swing, ()), height / fps, breaking.SPEED_LINE),
    )
    return Moves(
        sum(arrays.worst_cell(values)[0] / size > lines.value(line) for values, size, line in peaks),
        sway.pooled([swing], lambda piece: arrays.mean_square(arrays.centered(piece))) / length,
        sway.pooled([swing], lambda piece: arrays.above(piece, fps, lines.value(swaying.CUT))) / length,
    )


@dataclass(frozen=True)
class Shot:
    clip: Clip
    still: tuple[tuple[Rigid, ...], ...]
    looked: tuple[int, ...]
    idle: tuple[int, ...]
    rigids: Floats


@dataclass(frozen=True)
class Stage:
    found: Avatar
    groups: tuple[Group, ...]
    lines: Thresholds
    body: Cover
    cloth: Cover
    coverage: tuple[float, ...]
    shots: tuple[Shot, ...]
    length_m: float
    height_m: float
    load: float


def shot(found: Avatar, cloth: Cover, clip: Clip, sampling: Sampling, lines: Thresholds) -> Shot:
    count, cut, span = len(clip.ticks), lines.value(swaying.CUT), lines.value(swaying.SPAN)
    if not (clip.fps > 2.0 * cut and count >= span * clip.fps):
        raise Rejected(
            f"動き {clip.name} は、毎秒 {clip.fps} 刻みの {count} 刻みで、ばたつきを測れない。"
            f"直し方: 毎秒 {2.0 * cut:g} 刻みより細かく、{span:g} 秒以上の動きを渡す"
        )
    still = tuple(avatar.world(found, avatar.settled(found, tick.poses)) for tick in clip.ticks)
    idle = tuple(index for index in picked(count, sampling.idle_every) if clip.marks[index] is Tag.IDLE)
    if not idle:
        raise Rejected(f"動き {clip.name} の測る刻みに静止が無い。直し方: 静止で終わる動きを渡すか、間隔を短くする")
    rigids = arrays.stacked([casing.followed(cloth, casing.gathered(found, still[index])) for index in idle])
    return Shot(clip, still, tuple(picked(count, sampling.every)), idle, rigids)


def stage(
    found: Avatar, groups: Sequence[Group], played: Sequence[Clip], sampling: Sampling, lines: Thresholds
) -> Stage:
    if not played:
        raise Rejected("動きが1つも無い。直し方: 評価に使う動きを1つ以上渡す")
    body = casing.built(found)[0].cover
    cloth, coverage = clothing(found, groups)
    heights = [point[1] for point in body.rest]
    return Stage(
        found,
        tuple(groups),
        lines,
        body,
        cloth,
        coverage,
        tuple(shot(found, cloth, clip, sampling, lines) for clip in played),
        max(reach(found.strands[number]) for group in groups for number in group.strands),
        max(heights) - min(heights),
        load(found, groups),
    )


def observed(given: Stage, trial: Avatar, taken: Shot) -> list[Reading]:
    frames = swinging.run(trial, taken.clip.ticks, 1.0 / taken.clip.fps)
    placed = [frame.placed for frame in frames]
    found: list[list[Moves]] = [
        [
            moves(
                strand,
                trial.nodes[strand.bones[0]].parent,
                placed,
                taken.still,
                taken.clip.fps,
                given.height_m,
                given.lines,
            )
            for strand in (trial.strands[number] for number in group.strands)
        ]
        for group in given.groups
    ]
    points = {index: casing.gathered(trial, placed[index]) for index in {*taken.looked, *taken.idle}}

    def worn(cover: Cover, wanted: Sequence[int]) -> Floats:
        return arrays.stacked([casing.followed(cover, points[index]) for index in wanted])

    body, cloth, spacing = preview.surface(given.body), preview.surface(given.cloth), given.lines.value(denting.SPACING)
    dent = penetration.dent(
        body,
        cloth,
        worn(given.body, taken.looked),
        worn(given.cloth, taken.looked),
        spacing,
        given.lines.value(denting.SLACK),
    )
    lift = lifting.lift(
        body,
        cloth,
        worn(given.body, taken.idle),
        worn(given.cloth, taken.idle),
        taken.rigids,
        arrays.of([float(Tag.IDLE)] * len(taken.idle), "<i8"),
        spacing,
        given.length_m,
    )
    if lift is None:
        raise Rejected("静止の浮きを測れなかった。直し方: 静止の刻みのある動きを渡す")
    return [
        Reading(
            failures=sum(one.failures for one in group),
            penetration=max(dent.deepest_m / given.length_m, dent.share),
            flutter=max(one.flutter for one in group),
            load=load(trial, given.groups) / given.load,
            swing=max(one.swing for one in group),
            lift=lift.ratio,
            coverage=coverage,
        )
        for group, coverage in pairs(found, given.coverage)
    ]


@dataclass
class Bench:
    stage: Stage
    space: Space
    base: tuple[Reading, ...]
    kept: dict[str, tuple[Reading, ...]] = field(default_factory=dict[str, tuple[Reading, ...]])

    def measure(self, values: Mapping[str, float]) -> tuple[Reading, ...]:
        trial = applied(self.stage.found, self.stage.groups, values)
        name = knobs.key(self.space, [values[knob.name] for knob in self.space.knobs])
        if name not in self.kept:
            self.kept[name] = relative(raw(self.stage, trial), self.base)
        return self.kept[name]


def raw(given: Stage, trial: Avatar) -> tuple[Reading, ...]:
    return tuple(reading for taken in given.shots for reading in observed(given, trial, taken))


def relative(found: Sequence[Reading], base: Sequence[Reading]) -> tuple[Reading, ...]:
    return tuple(replace(own, swing=own.swing / first.swing) for own, first in pairs(found, base))


def bench(given: Stage) -> Bench:
    base = raw(given, given.found)
    names = [(taken.clip.name, group.name) for taken in given.shots for group in given.groups]
    for (motion, group), reading in pairs(names, base):
        if reading.swing < STILL:
            raise Rejected(
                f"元の設定では、動き {motion} で {group} がほとんど揺れず、揺れの下限を決められない。"
                "直し方: その鎖が揺れる動きを選ぶか、揺れない鎖を組から外す"
            )
    found = space(given.found, given.groups)
    return Bench(given, found, base, {knobs.key(found, knobs.original(found)): relative(base, base)})


def limits() -> Limits:
    return Limits(MIN_SWING, MAX_SWING, MAX_LIFT, MAX_CHANGE, 1.0, MIN_COVERAGE)


@dataclass(frozen=True)
class Tuned:
    bench: Bench
    problem: Problem
    plan: Plan
    outcomes: Mapping[str, Outcome]


def search(given: Bench, plan: Plan, line: Limits | None = None) -> Tuned:
    problem = Problem(given.space, given.measure, line or limits(), len(given.base))
    return Tuned(given, problem, plan, {name: run(problem, plan) for name, run in SEARCHES.items()})


def settings(found: Tuned) -> dict[str, Setting | None]:
    best = {name: outcome.best for name, outcome in found.outcomes.items()}
    return {
        "元の設定": knobs.original(found.bench.space),
        **{name: None if trial is None else trial.setting for name, trial in best.items()},
    }


def row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cell.replace('|', '/') for cell in cells)} |"


def ruled(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [row(head), row(["---"] * len(head)), *(row(cells) for cells in rows)]


def compared(found: Tuned, name: str, setting: Setting | None) -> list[str]:
    if setting is None:
        return [name, *["—"] * 7, "制約を満たす候補が無い"]
    score = evaluate.gathered(found.bench.measure(knobs.named(found.bench.space, setting)), found.problem.gather)
    change = knobs.change_ratio(found.bench.space, setting).rms
    judged = evaluate.judged(score, change, found.problem.limits)
    deep, flutter, cost = score.objectives
    return [
        name,
        f"{deep:.4g}",
        f"{flutter:.4g}",
        f"{cost:.3g}",
        f"{score.smallest_swing:.3g}〜{score.largest_swing:.3g}",
        f"{score.lift:.3g}",
        f"{score.coverage:.3g}",
        f"{change:.3g}",
        "満たす" if judged.feasible else f"満たさない({', '.join(judged.violated)})",
    ]


def shown(clip: Clip) -> str:
    return f"{clip.name}({clip.fps} fps、{len(clip.ticks)} 刻み)"


def report(found: Tuned) -> str:
    given, rows = found.bench.stage, settings(found)
    head = ("設定", "貫通", "ばたつき", "負荷", "揺れ(元=1)", "浮き", "面の範囲", "変更量", "制約")
    trials = [
        [
            name,
            str(len(outcome.trials)),
            str(outcome.duplicates),
            str(sum(trial.judged is None for trial in outcome.trials)),
            f"{outcome.feasible_rate * 100.0:.3g} %",
            str(len(outcome.front)),
        ]
        for name, outcome in found.outcomes.items()
    ]
    turned = [
        [knob.name, knob.part, *("—" if setting is None else f"{setting[index]:.4g}" for setting in rows.values())]
        for index, knob in enumerate(found.bench.space.knobs)
    ]
    looked = "、".join(shown(taken.clip) for taken in given.shots)
    return (
        "\n".join(
            (
                *ruled(head, [compared(found, name, setting) for name, setting in rows.items()]),
                "",
                *ruled(("手法", "試行", "重複", "測れなかった", "制約を満たす割合", "前線の数"), trials),
                "",
                *ruled(("つまみ", "部位", *rows), turned),
                "",
                f"動き: {looked}。種 {found.plan.seed}、予算 {found.plan.budget}、集団 {found.plan.population}",
                f"貫通は、最も深い食い込みを最も長い鎖({given.length_m:.3g} m)で割った値と、"
                "食い込んだ面積 × 時間の割合の、大きい方。ばたつきと浮きは鎖の長さで割った値。"
                "どの値も、動きと組の中の最悪",
                "負荷は、当たり判定の数から数えた代理で、処理時間の実測ではない",
                "線はどれも仮で、同じ動きで探して測った値。取り置きと人の比較の前なので「直した」とは言えない",
                "",
                "## 感度の説明",
                "",
                f"{EXPLAINED} が試した設定から、つまみごとに、指標がどれだけ動いたかを出す。",
            )
        )
        + "\n"
        + sensitivity.report(sensitivity.from_trials(found.bench.space, found.outcomes[EXPLAINED].trials))
    )


def joint_patch(found: Avatar, number: int, place: int, after: Joint) -> dict[str, Json]:
    strand = found.strands[number]
    return {
        "spring": number,
        "spring_name": strand.name,
        "joint": place,
        "node": strand.bones[place],
        "stiffness": after.stiffness,
        "dragForce": after.drag_force,
        "gravityPower": after.gravity_power,
        "hitRadius": after.hit_radius,
    }


def collider_patch(found: Avatar, before: Hit, after: Hit) -> dict[str, Json]:
    shape = before.shape
    ends = [shape.center] if isinstance(shape, Sphere) else [shape.head, shape.tail]
    names = {index: name for name, index in found.humanoid.items()}
    return {
        "node": before.bone,
        "humanoid": names.get(before.bone),
        "shape": "sphere" if isinstance(shape, Sphere) else "capsule",
        "points": [list(end) for end in ends],
        "radius_before": shape.radius,
        "radius": after.shape.radius,
    }


def patch(given: Bench, setting: Setting) -> dict[str, Json]:
    before = given.stage.found
    values = knobs.named(given.space, setting)
    after = applied(before, given.stage.groups, values)
    strands = pairs(before.strands, after.strands)
    hits = {old: new for one, other in strands for old, new in pairs(one.hits, other.hits) if old != new}
    return {
        "knobs": dict(values),
        "joints": [
            joint_patch(before, number, place, new)
            for number, (one, other) in enumerate(strands)
            for place, (old, new) in enumerate(pairs(one.chain.joints, other.chain.joints))
            if old != new
        ],
        "colliders": [collider_patch(before, old, new) for old, new in hits.items()],
    }


def patches(found: Tuned, vrm_sha256: str) -> str:
    settled = settings(found)
    candidates: dict[str, Json] = {
        name: None if setting is None else patch(found.bench, setting)
        for name, setting in settled.items()
        if name in found.outcomes
    }
    return jsonvalue.canonical(
        {
            "schema": SCHEMA,
            "vrm_sha256": vrm_sha256,
            "seed": found.plan.seed,
            "budget": found.plan.budget,
            "population": found.plan.population,
            "candidates": candidates,
        }
    )


@dataclass
class Options(argparse.Namespace):
    vrm: Path = Path()
    out: Path = Path()
    group: list[str] = field(default_factory=list[str])
    motion: list[str] = field(default_factory=list[str])
    budget: int = 16
    population: int = 6
    seed: int = 0
    fps: int = 30
    seconds: float = 3.0
    every: int = 10
    idle_every: int = 30


def options(arguments: Sequence[str] | None) -> Options:
    parser = argparse.ArgumentParser(
        prog="python -m yurecheck.engine.tuning",
        description="VRM 1.0 の揺れものの設定を、NSGA-II と同じ予算の乱択で探し、比較表と設定のパッチを出す",
    )
    known: list[tuple[str, Callable[[str], object], str]] = [
        ("--budget", int, "1つの手法が試す設定の数(既定 16)"),
        ("--population", int, "NSGA-II の集団の大きさ(既定 6)。予算より小さくする"),
        ("--seed", int, "乱数の種(既定 0)。両方の手法で同じ種を使う"),
        ("--fps", int, "1秒の刻みの数(既定 30)"),
        ("--seconds", float, "1つの動きの長さ(既定 3 秒。前後の静止の 2 秒を含む)"),
        ("--every", int, "貫通を測る間隔(既定 10 刻み)"),
        ("--idle-every", int, "浮きを測る間隔(既定 30 刻み)"),
    ]
    parser.add_argument("vrm", type=Path, help="VRM 1.0 のファイル")
    parser.add_argument("--out", required=True, type=Path, help="report.md と patch.json を書くフォルダ")
    parser.add_argument(
        "--group", action="append", help="揺れの鎖の名前の一部。書いた数だけ組を作る(既定は全部の鎖で1組)"
    )
    parser.add_argument(
        "--motion", action="append", choices=list(clips.MOTIONS), help=f"動き(既定は {'、'.join(MOTIONS)})"
    )
    for name, kind, told in known:
        parser.add_argument(name, type=kind, help=told)
    return parser.parse_args(arguments, Options())


def tune(found: Avatar, given: Options) -> Tuned:
    plan = Plan(given.budget, given.seed, given.population)
    if plan.population >= plan.budget:
        raise Rejected(
            f"集団 {plan.population} が予算 {plan.budget} 以上で、NSGA-II が1世代も進まず乱択と同じになる。"
            "直し方: --population を --budget より小さくする"
        )
    played = [clips.clip(found, name, given.fps, given.seconds) for name in given.motion or MOTIONS]
    sampling = Sampling(given.every, given.idle_every)
    return search(bench(stage(found, grouped(found, given.group), played, sampling, thresholds.load())), plan)


def main(arguments: Sequence[str] | None = None) -> int:
    given = options(arguments)
    try:
        given.out.mkdir(parents=True, exist_ok=True)
        found = tune(preview.loaded(given.vrm), given)
        text = report(found)
        sha256 = hashlib.sha256(given.vrm.read_bytes()).hexdigest()
        (given.out / "report.md").write_text(text, encoding="utf-8")
        (given.out / "patch.json").write_text(patches(found, sha256), encoding="utf-8")
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    except OSError as error:
        sys.stderr.write(f"結果を書けない: {error}。直し方: --out に、書き込めるフォルダを渡す\n")
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
