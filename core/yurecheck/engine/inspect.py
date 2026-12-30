import argparse
import hashlib
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

from yurecheck.assets import avatar, casing, clips, swinging
from yurecheck.assets.avatar import Avatar, Fit, Strand
from yurecheck.assets.casing import Cover
from yurecheck.assets.clips import Clip
from yurecheck.assets.skeleton import Bone
from yurecheck.engine import denting, preview, swaying, tuning
from yurecheck.engine.tuning import Sampling
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Floats, Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import breaking, thresholds
from yurecheck.judge import inspect as judging
from yurecheck.judge.inspect import Inspection, Judged, Measure, Motion, Reading, StyleProfile, Verdict
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import lifting, penetration
from yurecheck.metrics import swaying as sway
from yurecheck.metrics.penetration import Dent
from yurecheck.report import repro
from yurecheck.report.repro import Failure, Record
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Rigid, Sphere
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

MOTIONS = ("head_turn", "step_stop")
STYLE = "anime"
DONE = 0
FAILED = 2
UNMEASURED = 3
BROKEN = 4
CODES = {Verdict.PASS: DONE, Verdict.FAIL: FAILED, Verdict.UNMEASURED: UNMEASURED}

type Placed = Sequence[Sequence[Rigid]]


@dataclass(frozen=True)
class Stage:
    found: Avatar
    strands: tuple[Strand, ...]
    fit: Fit
    body: Cover
    cloth: Cover
    height_m: float
    length_m: float
    sampling: Sampling
    lines: Thresholds


@dataclass(frozen=True)
class Played:
    clip: Clip
    poses: Placed
    still: Placed
    placed: Placed


def stage(found: Avatar, sampling: Sampling, lines: Thresholds) -> Stage:
    (group,) = tuning.grouped(found)
    strands = tuple(found.strands[number] for number in group.strands)
    case, cloth = casing.built(found)
    heights = [point[1] for point in case.cover.rest]
    return Stage(
        found,
        strands,
        avatar.fitted(found.worn),
        case.cover,
        cloth,
        max(heights) - min(heights),
        max(tuning.reach(strand) for strand in strands),
        sampling,
        lines,
    )


def played(found: Avatar, clip: Clip) -> Played:
    poses = [avatar.settled(found, tick.poses) for tick in clip.ticks]
    frames = swinging.run(found, clip.ticks, 1.0 / clip.fps)
    return Played(clip, poses, [avatar.world(found, own) for own in poses], [frame.placed for frame in frames])


def seen(given: Stage, strand: Strand, run: Played) -> tuple[Values, Values, Floats]:
    actual, rigid = tuning.spots(run.placed, strand.bones), tuning.spots(run.still, strand.bones)
    parent = given.found.nodes[strand.bones[0]].parent
    drivers = [bone.WORLD if parent < 0 else poses[parent] for poses in run.still]
    axes = arrays.of([[list(row) for row in bone.affine(driver)] for driver in drivers], "<f8")
    return actual, rigid, arrays.seen_from(axes, actual, rigid)


def broken(given: Stage, strand: Strand, run: Played) -> list[Reading]:
    actual, rigid, swing = seen(given, strand, run)
    lost = [tick for tick in range(len(run.placed)) if arrays.nonfinite(arrays.frame(actual, tick))]
    if lost:
        count = float(arrays.nonfinite(actual))
        return [Reading(Measure.NONFINITE, count, lost[0], lost[-1], strand.name, strand.bones)]
    places = tuple(range(len(strand.bones)))
    stretch = arrays.stretched(
        arrays.spans(actual, places[:-1], places[1:]),
        arrays.spans(rigid, places[:-1], places[1:]),
        given.lines.value(breaking.FLOOR),
    )
    peaks = (
        (Measure.STRETCH, stretch, 1.0),
        (Measure.REACH, arrays.lengths(swing), tuning.reach(strand)),
        (Measure.SPEED, arrays.moved(swing, ()), given.height_m / run.clip.fps),
    )
    found = [Reading(Measure.NONFINITE, 0.0, 0, 0, strand.name, strand.bones)]
    for measure, values, size in peaks:
        value, tick, _ = arrays.worst_cell(values)
        found.append(Reading(measure, value / size, tick, tick, strand.name, strand.bones))
    return found


def swung(given: Stage, strand: Strand, run: Played) -> list[Reading]:
    _, _, swing = seen(given, strand, run)
    fps, length = float(run.clip.fps), tuning.reach(strand)
    cut, span = given.lines.value(swaying.CUT), given.lines.value(swaying.SPAN)
    whole = sway.measured([swing], fps, cut, span, length)
    _, top, _ = arrays.worst_cell(arrays.lengths(arrays.centered(swing)))
    found = [Reading(Measure.SWING, whole.swing_m / length, top, top, strand.name, strand.bones)]
    if whole.flutter_m is not None:
        width = math.ceil(span * fps)
        starts = range(0, len(run.placed) - width + 1, max(1, width // 2))
        first = max(starts, key=lambda start: flutter(arrays.rows(swing, start, width), fps, cut))
        last = first + width - 1
        found.append(Reading(Measure.FLUTTER, whole.flutter_m / length, first, last, strand.name, strand.bones))
    return found


def flutter(piece: Values, fps: float, cut: float) -> float:
    return sway.pooled([piece], lambda values: arrays.above(values, fps, cut))


def nearest(given: Stage, placed: Sequence[Rigid], place: Vector) -> Strand:
    return min(
        given.strands,
        key=lambda strand: min(math.dist(placed[index].position, place) for index in strand.bones),
    )


def everything(given: Stage) -> tuple[int, ...]:
    return tuple(sorted({index for strand in given.strands for index in strand.bones}))


def touched(given: Stage, run: Played) -> list[Reading]:
    count, sampling = len(run.placed), given.sampling
    looked = tuning.picked(count, sampling.every)
    idle = [tick for tick in tuning.picked(count, sampling.idle_every) if run.clip.marks[tick] is Tag.IDLE]
    skin, hair = (casing.tracked(cover.sources, cover.added) for cover in (given.body, given.cloth))
    points = {tick: avatar.wrapped(given.fit, run.placed[tick]) for tick in {*looked, *idle}}
    bodies = {tick: casing.posed(skin, found) for tick, found in points.items()}
    cloths = {tick: casing.posed(hair, found) for tick, found in points.items()}
    rigids = {tick: casing.posed(hair, avatar.wrapped(given.fit, run.still[tick])) for tick in idle}
    body, cloth, spacing = preview.surface(given.body), preview.surface(given.cloth), given.lines.value(denting.SPACING)

    def stacked(found: dict[int, Floats], ticks: Sequence[int]) -> Floats:
        return arrays.stacked([found[tick] for tick in ticks])

    def lift(ticks: Sequence[int]) -> float:
        marks = arrays.of([float(Tag.IDLE)] * len(ticks), "<i8")
        surfaces = (stacked(bodies, ticks), stacked(cloths, ticks), stacked(rigids, ticks))
        found = lifting.lift(body, cloth, *surfaces, marks, spacing, given.length_m)
        return 0.0 if found is None else found.ratio

    dent = penetration.dent(
        body, cloth, stacked(bodies, looked), stacked(cloths, looked), spacing, given.lines.value(denting.SLACK)
    )
    found = dented(given, run, dent, looked[dent.frame])
    if idle:
        high = max(idle, key=lambda tick: lift([tick]))
        found.append(Reading(Measure.LIFT, lift(idle), high, high, tuning.WHOLE, everything(given)))
    return found


def dented(given: Stage, run: Played, dent: Dent, tick: int) -> list[Reading]:
    if dent.place is None:
        part, bones = tuning.WHOLE, everything(given)
    else:
        strand = nearest(given, run.placed[tick], dent.place)
        part, bones = strand.name, strand.bones
    return [
        Reading(measure, value, tick, tick, part, bones)
        for measure, value in ((Measure.PENETRATION, dent.deepest_m), (Measure.SHARE, dent.share))
    ]


def measured(given: Stage, run: Played) -> Motion:
    found = [reading for strand in given.strands for reading in broken(given, strand, run)]
    lost = any(reading.measure is Measure.NONFINITE and reading.value > 0.0 for reading in found)
    if not lost and all(math.isfinite(reading.value) for reading in found):
        for strand in given.strands:
            found.extend(swung(given, strand, run))
        found.extend(touched(given, run))
    return Motion(run.clip.name, float(run.clip.fps), tuple(found))


def strand_json(strand: Strand) -> dict[str, Json]:
    return {
        "name": strand.name,
        "center": strand.center,
        "joints": [
            {
                "node": index,
                "stiffness": joint.stiffness,
                "dragForce": joint.drag_force,
                "gravityPower": joint.gravity_power,
                "gravityDir": list(joint.gravity_dir),
                "hitRadius": joint.hit_radius,
            }
            for index, joint in zip(strand.bones, strand.chain.joints, strict=True)
        ],
        "colliders": [
            {
                "node": hit.bone,
                "points": [
                    list(end)
                    for end in (
                        (hit.shape.center,) if isinstance(hit.shape, Sphere) else (hit.shape.head, hit.shape.tail)
                    )
                ],
                "radius": hit.shape.radius,
            }
            for hit in strand.hits
        ],
    }


def reproduced(given: Stage, run: Played, found: Judged, sha256: str) -> repro.ReproCase | None:
    check = found.worst
    if check is None or check.reading is None or found.verdict is not Verdict.FAIL:
        return None
    reading, count = check.reading, len(run.placed)
    names = {index: name for name, index in given.found.humanoid.items()}
    chosen = [strand for strand in given.strands if set(strand.bones) & set(reading.bones)]
    drivers = {hit.bone for strand in chosen for hit in strand.hits}
    drivers |= {strand.center for strand in chosen if strand.center is not None}
    settings: dict[str, Json] = {
        "vrm_sha256": sha256,
        "motion": run.clip.name,
        "fps": run.clip.fps,
        "every": given.sampling.every,
        "idle_every": given.sampling.idle_every,
        "strands": [strand_json(strand) for strand in chosen],
    }
    record = Record(
        f"vrm:{sha256}",
        tuple(
            Bone(node.name, node.parent, bone.affine(node.rest), names.get(index))
            for index, node in enumerate(given.found.nodes)
        ),
        tuple(tick / run.clip.fps for tick in range(count)),
        (1.0 / run.clip.fps,) * count,
        run.clip.marks,
        (False,) * count,
        tuple(tick.reset for tick in run.clip.ticks),
        arrays.of([[[list(row) for row in bone.affine(pose)] for pose in poses] for poses in run.poses], "<f8"),
        tuning.spots(run.placed, range(len(given.found.nodes))),
        settings,
    )
    told = judging.TOLD[check.measure].title
    reason = f"{told} {judging.sized(check.measure, reading.value)}(線 {judging.sized(check.measure, check.limit)})"
    failure = Failure(reading.first_tick, reading.last_tick, reading.bones, reason)
    return repro.cut(record, failure, drivers=sorted(drivers))


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(BROKEN, f"{self.prog}: {message}\n")


@dataclass
class Options(argparse.Namespace):
    vrm: Path = Path()
    motions: list[str] = field(default_factory=lambda: list(MOTIONS))
    style: str = STYLE
    profile: Path | None = None
    fps: int = clips.FPS
    seconds: float = clips.SECONDS
    every: int = preview.EVERY
    idle_every: int = preview.IDLE_EVERY
    json: bool = False
    repro: Path | None = None


def options(arguments: Sequence[str] | None) -> Options:
    parser = Parser(
        prog="python -m yurecheck inspect",
        description="VRM 1.0 を1体受け取り、動きを流して測り、作風の線と比べた合否と最悪の刻みを出す",
        epilog="終了コード: 0 合格、2 不合格、3 計測の不成立か入力の不正、4 起動や環境の障害。作風の線はどれも仮",
    )
    parser.add_argument("vrm", type=Path, help="VRM 1.0 のファイル")
    parser.add_argument(
        "--motions", nargs="+", choices=list(clips.MOTIONS), help=f"流す動き(既定は {' '.join(MOTIONS)})"
    )
    lines = parser.add_mutually_exclusive_group()
    lines.add_argument("--style", choices=list(judging.STYLES), help=f"作風(既定は {STYLE})")
    lines.add_argument("--profile", type=Path, help="作風の線を書いた JSON のファイル")
    known: list[tuple[str, Callable[[str], object], str]] = [
        ("--fps", int, f"1秒の刻みの数(既定 {clips.FPS})"),
        ("--seconds", float, f"1つの動きの長さ(既定 {clips.SECONDS:g} 秒。前後の静止の 2 秒を含む)"),
        ("--every", int, f"貫通を測る間隔(既定 {preview.EVERY} 刻み)"),
        ("--idle-every", int, f"浮きを測る間隔(既定 {preview.IDLE_EVERY} 刻み)"),
        ("--repro", Path, "不合格の動きごとに、最小の再現の JSON を書くフォルダ"),
    ]
    for name, kind, told in known:
        parser.add_argument(name, type=kind, help=told)
    parser.add_argument("--json", action="store_true", help="結果を JSON で出す")
    return parser.parse_args(arguments, Options())


def inspected(given: Options, chosen: StyleProfile) -> Inspection:
    found, lines = preview.loaded(given.vrm), thresholds.load()
    ready = stage(found, Sampling(given.every, given.idle_every), lines)
    sha256 = hashlib.sha256(given.vrm.read_bytes()).hexdigest()
    motions: list[Judged] = []
    for name in dict.fromkeys(given.motions):
        run = played(found, clips.clip(found, name, given.fps, given.seconds))
        judged = judging.judged(measured(ready, run), judging.limits(chosen, lines))
        motions.append(judged)
        case = None if given.repro is None else reproduced(ready, run, judged, sha256)
        if case is not None and given.repro is not None:
            path = given.repro / f"{name}.json"
            repro.write(path, case)
            sys.stderr.write(f"再現を書いた: {path}\n")
    return Inspection(chosen, tuple(motions))


def main(arguments: Sequence[str] | None = None) -> int:
    given = options(arguments)
    try:
        found = inspected(given, judging.style(given.style) if given.profile is None else judging.load(given.profile))
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return UNMEASURED
    except OSError as error:
        sys.stderr.write(f"結果を書けない: {error}。直し方: --repro に、書き込めるフォルダを渡す\n")
        return BROKEN
    text = jsonvalue.canonical(judging.as_json(found)) if given.json else judging.report(found)
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()
    return CODES[found.verdict]


if __name__ == "__main__":
    sys.exit(main())
