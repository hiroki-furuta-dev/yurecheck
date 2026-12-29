import math
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from yurecheck.assets import avatar, casing, clips, swinging, variants
from yurecheck.assets.avatar import Avatar
from yurecheck.assets.casing import Cover
from yurecheck.assets.clips import Clip
from yurecheck.engine import denting, filming
from yurecheck.engine import swaying as swayed
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Floats, Values
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import lifting, penetration, swaying
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Dent, Surface
from yurecheck.metrics.swaying import Sway
from yurecheck.render import drawing, movie, sheets
from yurecheck.render.drawing import Camera, Image, Part
from yurecheck.ruler import vec
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.tags import Tag

EVERY = 10
IDLE_EVERY = 30
USAGE = (
    "使い方: python -m yurecheck.engine.preview <VRM のファイル> <動き> <変種> <動画のファイル> "
    "[貫通を測る間隔] [浮きを測る間隔]\n"
    f"動き: {', '.join(clips.MOTIONS)}\n変種: {', '.join(variants.VARIANTS)}\n"
    f"間隔は刻みの数。省くと貫通は {EVERY}、浮きは {IDLE_EVERY}。1 なら全部の刻みを測る。"
    "シミュレーションと動画は、いつも全部の刻みを使う\n"
)


@dataclass(frozen=True)
class Take:
    body: Surface
    cloth: Surface
    bodies: Floats
    cloths: Floats
    rigids: Floats
    extents: Values
    marks: tuple[Tag, ...]
    fps: int
    length_m: float
    swings: Values


@dataclass(frozen=True)
class Scores:
    dent: Dent
    lift: Lift | None
    every: int
    idle_every: int


def surface(cover: Cover) -> Surface:
    return Surface(cover.rest, cover.triangles)


def longest(found: Avatar) -> float:
    return max(
        math.fsum(vec.length(joint.translation) for joint in strand.chain.joints[1:]) for strand in found.strands
    )


def extent(points: Values) -> list[list[float]]:
    found = arrays.bounds(points)
    if found is None:
        raise Rejected("体の頂点が無い。直し方: 体のメッシュを渡す")
    return list(found)


def take(found: Avatar, clip: Clip) -> Take:
    case, cloth = casing.built(found)
    fit = avatar.fitted(found.worn)
    skin, hair = (casing.tracked(cover.sources, cover.added) for cover in (case.cover, cloth))
    bodies: list[Floats] = []
    cloths: list[Floats] = []
    rigids: list[Floats] = []
    extents: list[list[list[float]]] = []
    swings: list[list[list[float]]] = []
    for tick, frame in zip(clip.ticks, swinging.run(found, clip.ticks, 1.0 / clip.fps), strict=True):
        swung = avatar.wrapped(fit, frame.placed)
        resting = avatar.world(found, avatar.settled(found, tick.poses))
        still = avatar.wrapped(fit, resting)
        swings.append([list(apart) for apart in swinging.swings(found, resting, frame.placed)])
        bodies.append(casing.posed(skin, swung))
        cloths.append(casing.posed(hair, swung))
        rigids.append(casing.posed(hair, still))
        extents.append(extent(casing.posed(skin, still)))
    return Take(
        surface(case.cover),
        surface(cloth),
        arrays.stacked(bodies),
        arrays.stacked(cloths),
        arrays.stacked(rigids),
        arrays.of(extents, "<f8"),
        clip.marks,
        clip.fps,
        longest(found),
        arrays.of(swings, "<f8"),
    )


def measure(shot: Take, every: int, idle_every: int, lines: Thresholds) -> Scores:
    if min(every, idle_every) < 1:
        raise Rejected(f"測る間隔 {every}、{idle_every} に正でない数がある。直し方: 1 以上の整数で書く")
    spacing, slack = lines.value(denting.SPACING), lines.value(denting.SLACK)
    dent = penetration.dent(shot.body, shot.cloth, shot.bodies[::every], shot.cloths[::every], spacing, slack)
    lift = lifting.lift(
        shot.body,
        shot.cloth,
        shot.bodies[::idle_every],
        shot.cloths[::idle_every],
        shot.rigids[::idle_every],
        arrays.of([float(tag) for tag in shot.marks[::idle_every]], "<i8"),
        spacing,
        shot.length_m,
    )
    return Scores(replace(dent, frame=dent.frame * every), lift, every, idle_every)


def sway(shot: Take, lines: Thresholds) -> Sway:
    return swaying.measured(
        [shot.swings], float(shot.fps), lines.value(swayed.CUT), lines.value(swayed.SPAN), shot.length_m
    )


def cameras(shot: Take, dent: Dent) -> tuple[Camera, ...]:
    around = drawing.views(shot.extents, shot.length_m, filming.WIDTH, filming.HEIGHT)
    return (*around, filming.closeup(shot.bodies, shot.cloths, dent, shot.length_m))


def film(shot: Take, dent: Dent) -> Iterator[Image]:
    count = len(shot.body.rest)
    behind = tuple((first + count, second + count, third + count) for first, second, third in shot.cloth.triangles)
    model = drawing.gathered((Part(shot.body.triangles, filming.SKIN), Part(behind, filming.HAIR)))
    return sheets.film(shot.bodies, shot.cloths, model, cameras(shot, dent))


def report(shot: Take, scores: Scores) -> str:
    dent, lift = scores.dent, scores.lift
    raised = "静止の刻みを測っていない" if lift is None else f"{lift.high_m * 1000.0:.3g} mm({lift.ratio:.3g})"
    return (
        f"最も深い食い込み: {dent.deepest_m * 1000.0:.3g} mm(刻み {dent.frame}、{shot.marks[dent.frame].name})\n"
        f"食い込んだ面積 × 時間: {dent.share * 100.0:.3g} %\n"
        f"静止の浮き: {raised}\n"
        f"全 {len(shot.marks)} 刻みのうち、貫通は {scores.every} 刻みごと、浮きは {scores.idle_every} 刻みごとに測った。"
        "かっこの中は、最も長い鎖の長さで割った値。合否は付けていない\n"
    )


def loaded(path: Path) -> Avatar:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise Rejected(f"VRM のファイルを読めない: {error}。直し方: ある VRM 1.0 のファイルを渡す") from error
    return avatar.load(data)


def main(arguments: Sequence[str]) -> int:
    if len(arguments) not in (4, 5, 6) or not all(text.isdecimal() for text in arguments[4:]):
        sys.stderr.write(USAGE)
        return 2
    path, motion, variant, kept, *given = arguments
    every, idle_every = (*(int(text) for text in given), *(EVERY, IDLE_EVERY)[len(given) :])
    try:
        found = variants.applied(loaded(Path(path)), variant)
        shot = take(found, clips.clip(found, motion))
        scores = measure(shot, every, idle_every, thresholds.load())
        sys.stdout.buffer.write(report(shot, scores).encode("utf-8"))
        sys.stdout.buffer.flush()
        movie.write(film(shot, scores.dent), f"{shot.fps}/1", Path(kept))
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
