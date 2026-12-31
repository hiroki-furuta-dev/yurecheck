import hashlib
import struct
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from yurecheck.assets import avatar, swinging
from yurecheck.assets.avatar import Avatar
from yurecheck.engine import job, suite
from yurecheck.engine.job import Tool
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.ruler import bone
from yurecheck.ruler.bone import Rigid
from yurecheck.synthetic import header, scene
from yurecheck.trace import store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording

ENGINES: Mapping[str, header.Engine] = {"unity": "unity", "unreal": "unreal"}

type Poses = list[tuple[Rigid, ...]]


@dataclass
class Move:
    reset: bool
    teleport: bool
    poses: dict[int, Rigid] = field(default_factory=dict[int, Rigid])


@dataclass
class Flow:
    sections: dict[str, dict[str, Json]] = field(default_factory=dict[str, dict[str, Json]])
    asset_file: str = ""
    asset_sha256: str = ""
    tool: str = ""
    fps: int = 0
    bones: list[str] = field(default_factory=list[str])
    moves: list[Move] = field(default_factory=list[Move])


def worded(word: str) -> str:
    return bytes.fromhex(word.removeprefix("x")).decode("utf-8")


def real(word: str) -> float:
    return struct.unpack(">d", bytes.fromhex(word))[0]


def table(rows: list[list[str]]) -> dict[str, Json]:
    rows.pop()
    found: dict[str, Json] = {}
    while rows[-1][0] != "end":
        key = worded(rows.pop()[1])
        found[key] = value(rows)
    rows.pop()
    return found


def value(rows: list[list[str]]) -> Json:
    if rows[-1][0] == "table":
        return table(rows)
    kind, *rest = rows.pop()
    if kind == "list":
        items: list[Json] = []
        while rows[-1][0] != "end":
            items.append(value(rows))
        rows.pop()
        return items
    if kind == "text":
        return worded(rest[0])
    if kind == "integer":
        return int(rest[0])
    if kind == "double":
        return real(rest[0])
    return {"true": True, "false": False}.get(kind)


def parsed(text: str) -> Flow:
    first, *lines = text.splitlines()
    if first != job.FORMAT:
        raise Rejected(f"仕事の版が違う: {first}。直し方: 同じ commit の Python で仕事を書き直す")
    rows = [line.split(" ") for line in reversed(lines)]
    found = Flow()
    while rows:
        word, *rest = rows.pop()
        if word == "section":
            found.sections[rest[0]] = table(rows)
        elif word == "asset":
            found.asset_file, found.asset_sha256 = worded(rest[0]), rest[1]
        elif word == "tool":
            found.tool = rest[0]
        elif word == "dt":
            found.fps = int(rest[1])
        elif word == "bone":
            found.bones.append(worded(rest[0]))
        elif word == "tick":
            found.moves.append(Move("reset" in rest, "teleport" in rest))
        elif word == "pose":
            x, y, z, *turn = map(real, rest[1:])
            turn_x, turn_y, turn_z, turn_w = turn
            found.moves[-1].poses[int(rest[0])] = Rigid((x, y, z), (turn_x, turn_y, turn_z, turn_w))
        elif word != "joint":
            raise Rejected(f"模擬の受け口が知らない行がある: {word}。直し方: dispatch が書いた仕事を渡す")
    return found


def played(found: Avatar, given: Flow) -> tuple[Poses, Poses, Poses]:
    poses = [node.rest for node in found.nodes]
    tails: tuple[bone.Tails, ...] | None = None
    primary: Poses = []
    final: Poses = []
    placed: Poses = []
    for move in given.moves:
        for index, pose in move.poses.items():
            poses[index] = pose
        primary.append(tuple(poses))
        if given.tool != Tool.OFF:
            frame = swinging.advanced(found, None if move.reset else tails, poses, 1.0 / given.fps)
            tails, poses = frame.tails, list(frame.poses)
        final.append(tuple(poses))
        placed.append(avatar.world(found, poses))
    return primary, final, placed


def recorded(found: Avatar, given: Flow) -> Recording:
    primary, final, placed = played(found, given)
    count = len(given.moves)
    affines = [[bone.affine(pose) for pose in poses] for poses in primary]
    ticks = [
        {
            **scene.tick_row(index, given.fps, affines[index], move.teleport),
            "reset": move.reset or index == 0,
        }
        for index, move in enumerate(given.moves)
    ]
    loaded = {
        "dt": arrays.of([1.0 / given.fps] * count, "<f8"),
        "frame_tags": arrays.of([0.0] * count, "|u1"),
        "bones/primary": arrays.of([scene.nested(rows) for rows in affines], "<f8"),
        "bones/final": arrays.of([scene.nested([bone.affine(pose) for pose in poses]) for poses in final], "<f8"),
        "bones/pos": arrays.of([[list(pose.position) for pose in poses] for poses in placed], "<f4"),
        "bones/rot": arrays.of([[list(pose.rotation) for pose in poses] for poses in placed], "<f4"),
    }
    whole = header.header(ENGINES[jsonvalue.text(given.sections["engine"], "name")], count, given.fps)
    sections: dict[str, Json] = {"schema": "yurecheck.trace/1.0.0"}
    for name, members in {"machine": {}, **given.sections}.items():
        base = jsonvalue.member(whole, name)
        sections[name] = {**members, **{key: base[key] for key in suite.RECEIVED.get(name, ())}}
    return Recording(sections, loaded, ticks, [], summary.count(loaded, ticks))


def run(directory: Path) -> int:
    paths = sorted((directory / "jobs").glob("*.job"))
    for path in paths:
        given = parsed(path.read_text(encoding="utf-8"))
        asset = (directory / "assets" / given.asset_file).read_bytes()
        found = avatar.load(asset)
        if (
            hashlib.sha256(asset).hexdigest() != given.asset_sha256
            or [node.name for node in found.nodes] != given.bones
        ):
            raise Rejected(f"素材が仕事 {path.stem} と違う。直し方: 仕事と素材を一緒に書き出し直す")
        store.write(directory / "results" / path.stem, recorded(found, given))
    return len(paths)


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 1:
        sys.stderr.write("使い方: python -m yurecheck.synthetic.runner <仕事のフォルダ>\n")
        return 2
    try:
        run(Path(arguments[0]))
    except (Rejected, OSError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
