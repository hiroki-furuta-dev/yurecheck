import argparse
import sys
import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from yurecheck.assets import clips, variants
from yurecheck.assets.avatar import Avatar
from yurecheck.engine import preview
from yurecheck.engine.preview import Scores, Take
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics.swaying import Sway
from yurecheck.rating import bundle, session
from yurecheck.rating.bundle import Material, Origin, SecretKey
from yurecheck.render import movie
from yurecheck.trace.manifest import Rejected

BASE = "default"


class Pairing(StrEnum):
    NONE = "none"
    BASE = "default"


@dataclass(frozen=True)
class Body:
    name: str
    lineage: str
    path: Path


@dataclass(frozen=True)
class Run:
    body: Body
    motion: str
    variant: str

    @property
    def run_id(self) -> str:
        return f"{self.body.name}/{self.motion}/{self.variant}"


@dataclass(frozen=True)
class Plan:
    bodies: tuple[Body, ...]
    motions: tuple[str, ...]
    variants: tuple[str, ...]
    pairing: Pairing = Pairing.NONE
    every: int = preview.EVERY
    idle_every: int = preview.IDLE_EVERY


def known(names: Sequence[str], allowed: Sequence[str], what: str) -> None:
    session.unique(names, what)
    missing = [name for name in names if name not in allowed]
    if missing or not names:
        raise Rejected(
            f"{what}に、無い名前があるか、1つも無い: {', '.join(missing)}。直し方: 次から選ぶ: {', '.join(allowed)}"
        )


def checked(plan: Plan) -> None:
    names = [body.name for body in plan.bodies]
    session.unique(names, "体の名前")
    if not names or not all(body.name and body.lineage and "/" not in body.name for body in plan.bodies):
        raise Rejected("体が無いか、体の名前か系統が空か、名前に / がある。直し方: 体ごとに名前・系統・パスを書く")
    known(plan.motions, tuple(clips.MOTIONS), "動き")
    known(plan.variants, tuple(variants.VARIANTS), "変種")
    if plan.pairing is Pairing.BASE and (BASE not in plan.variants or len(plan.variants) < 2):
        raise Rejected(f"比べる組を作れない。直し方: 変種に {BASE} と、ほかの変種を1つ以上入れる")
    if min(plan.every, plan.idle_every) < 1:
        raise Rejected(f"測る間隔 {plan.every}、{plan.idle_every} に正でない数がある。直し方: 1 以上の整数で書く")


def runs(plan: Plan) -> tuple[Run, ...]:
    return tuple(
        Run(body, motion, variant) for body in plan.bodies for motion in plan.motions for variant in plan.variants
    )


def pairs(plan: Plan) -> list[tuple[str, str]]:
    if plan.pairing is Pairing.NONE:
        return []
    return [(Run(run.body, run.motion, BASE).run_id, run.run_id) for run in runs(plan) if run.variant != BASE]


def metrics(shot: Take, scores: Scores, sway: Sway) -> dict[str, float | None]:
    dent, lift, length = scores.dent, scores.lift, shot.length_m
    return {
        "dent_deepest_m": dent.deepest_m,
        "dent_deepest_ratio": dent.deepest_m / length,
        "dent_share": dent.share,
        "lift_high_m": None if lift is None else lift.high_m,
        "lift_high_ratio": None if lift is None else lift.ratio,
        "sway_offset_m": sway.offset_m,
        "sway_offset_ratio": sway.offset_m / length,
        "sway_swing_m": sway.swing_m,
        "sway_swing_ratio": sway.swing_m / length,
        "sway_flutter_m": sway.flutter_m,
        "sway_flutter_ratio": None if sway.flutter_m is None else sway.flutter_m / length,
    }


def material(run: Run, given: Avatar, plan: Plan, lines: Thresholds, video: Path) -> Material:
    try:
        found = variants.applied(given, run.variant)
        shot = preview.take(found, clips.clip(found, run.motion))
        scores = preview.measure(shot, plan.every, plan.idle_every, lines)
        measured = metrics(shot, scores, preview.sway(shot, lines))
        movie.write(preview.film(shot, scores.dent), f"{shot.fps}/1", video)
    except Rejected as error:
        raise Rejected(f"{run.run_id} を作れない: {error}") from error
    return Material(Origin(run.run_id, run.body.lineage, run.motion, run.variant, measured), video)


def materials(plan: Plan, lines: Thresholds, home: Path) -> Iterator[Material]:
    avatars = {body.name: preview.loaded(body.path) for body in plan.bodies}
    for number, run in enumerate(runs(plan)):
        yield material(run, avatars[run.body.name], plan, lines, home / f"{number}.mp4")


def prepare(plan: Plan, seed: int, directory: Path, key_path: Path) -> SecretKey:
    checked(plan)
    bundle.places(directory, key_path, ())
    total = len(runs(plan))
    with tempfile.TemporaryDirectory(prefix="yurecheck-") as home:
        made: list[Material] = []
        for item in materials(plan, thresholds.load(), Path(home)):
            made.append(item)
            sys.stderr.write(f"{len(made)}/{total} {item.origin.run_id}\n")
        return bundle.build(made, pairs(plan), seed, directory, key_path)


@dataclass
class Options(argparse.Namespace):
    directory: Path = Path()
    key: Path = Path()
    body: list[list[str]] = field(default_factory=list[list[str]])
    motion: list[str] = field(default_factory=lambda: list(clips.MOTIONS))
    variant: list[str] = field(default_factory=lambda: list(variants.VARIANTS))
    pairs: Pairing = Pairing.NONE
    seed: int = 0
    every: int = preview.EVERY
    idle_every: int = preview.IDLE_EVERY


def options(arguments: Sequence[str] | None) -> Options:
    parser = argparse.ArgumentParser(
        prog="python -m yurecheck.engine.prepare",
        description="VRM・動き・変種の全部の組の動画と指標を作り、盲検の評価のディレクトリと対応表に分けて書く",
    )
    parser.add_argument("directory", type=Path, help="評価者に渡すディレクトリ(まだ無いか、空のもの)")
    parser.add_argument("--key", required=True, type=Path, help="対応表のパス。評価者に渡さない場所に置く")
    parser.add_argument(
        "--body",
        required=True,
        action="append",
        nargs=3,
        metavar=("名前", "系統", "VRM"),
        help="体。くり返して書ける。同じ体から作った物は、系統を同じ名前にする",
    )
    parser.add_argument("--motion", nargs="+", help=f"動き(既定は全部: {', '.join(clips.MOTIONS)})")
    parser.add_argument("--variant", nargs="+", help=f"変種(既定は全部: {', '.join(variants.VARIANTS)})")
    parser.add_argument(
        "--pairs",
        type=Pairing,
        choices=list(Pairing),
        help=f"2本を比べる組。{Pairing.BASE} は、同じ体と動きで {BASE} とほかの変種を1つずつ組にする(既定 {Pairing.NONE})",
    )
    parser.add_argument("--seed", type=int, help="盲検の ID を決める種(既定 0)")
    parser.add_argument("--every", type=int, help=f"貫通を測る刻みの間隔(既定 {preview.EVERY})")
    parser.add_argument("--idle-every", type=int, help=f"浮きを測る刻みの間隔(既定 {preview.IDLE_EVERY})")
    return parser.parse_args(arguments, Options())


def main(arguments: Sequence[str] | None = None) -> int:
    given = options(arguments)
    bodies = tuple(Body(name, lineage, Path(path)) for name, lineage, path in given.body)
    plan = Plan(bodies, tuple(given.motion), tuple(given.variant), given.pairs, given.every, given.idle_every)
    try:
        key = prepare(plan, given.seed, given.directory, given.key)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.write(
        f"動画 {len(key.videos)} 本、比べる組 {len(key.couples)} 個を {given.directory} に書いた。"
        f"対応表 {given.key} は評価者に渡さない\n"
        f"評価を始める: python -m yurecheck.rating.serve {given.directory} --rater r01 --group creator --out ratings.jsonl\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
