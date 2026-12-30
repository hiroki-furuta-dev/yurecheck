import argparse
import hashlib
import json
import struct
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.assets import avatar, gltf, vrm
from yurecheck.assets.avatar import Hit
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.ruler.bone import Capsule, Sphere
from yurecheck.trace.manifest import Rejected

SCHEMA = "yurecheck.tuning/1.0.0"
EXTENDED = "VRMC_springBone_extended_collider"
DEFAULTS: Mapping[str, float] = {"stiffness": 1.0, "dragForce": 0.5, "gravityPower": 0.0, "hitRadius": 0.0}
SHOWN = 10
DECODER = json.JSONDecoder()
BLANK = " \t\r\n"

Step = str | int


@dataclass(frozen=True)
class Turn:
    spring: int
    name: str
    joint: int
    node: int
    values: Mapping[str, float]


@dataclass(frozen=True)
class Resize:
    before: Hit
    radius: float


@dataclass(frozen=True)
class Patch:
    vrm_sha256: str
    joints: tuple[Turn, ...]
    colliders: tuple[Resize, ...]


@dataclass(frozen=True)
class Change:
    path: tuple[Step, ...]
    before: float
    after: float

    @property
    def shown(self) -> str:
        return f"{where(self.path)}: 今 {self.before:g}、パッチ {self.after:g}"


@dataclass(frozen=True)
class Plan:
    changes: tuple[Change, ...]
    conflicts: tuple[str, ...]


def where(path: Sequence[Step]) -> str:
    return "".join(f"[{step}]" if isinstance(step, int) else f".{step}" for step in path).removeprefix(".")


def required(found: Mapping[str, Json], key: str) -> float:
    if key not in found:
        raise MalformedJson(f"{key} が無い。直し方: engine.tuning が書いた patch.json をそのまま渡す")
    return jsonvalue.number(found, key, 0.0)


def turn(found: Mapping[str, Json]) -> Turn:
    values = {key: required(found, key) for key in DEFAULTS}
    if not 0.0 <= values["dragForce"] <= 1.0 or min(values["stiffness"], values["hitRadius"]) < 0.0:
        raise MalformedJson("関節の値が範囲の外。直し方: dragForce は 0〜1、stiffness と hitRadius は 0 以上にする")
    spring, joint, node = (jsonvalue.integer(found, key) for key in ("spring", "joint", "node"))
    return Turn(spring, jsonvalue.text(found, "spring_name"), joint, node, values)


def resize(found: Mapping[str, Json]) -> Resize:
    kind, node, size = (
        jsonvalue.text(found, "shape"),
        jsonvalue.integer(found, "node"),
        required(found, "radius_before"),
    )
    points: list[tuple[float, float, float]] = []
    for point in jsonvalue.sequence(found, "points"):
        x, y, z = jsonvalue.vector({"points": point}, "points", (0.0, 0.0, 0.0))
        points.append((x, y, z))
    radius = required(found, "radius")
    if radius < 0.0:
        raise MalformedJson("コライダーの半径が負。直し方: radius を 0 以上にする")
    if kind == "sphere" and len(points) == 1:
        return Resize(Hit(node, Sphere(points[0], size)), radius)
    if kind == "capsule" and len(points) == 2:
        return Resize(Hit(node, Capsule(points[0], points[1], size)), radius)
    raise MalformedJson("コライダーの形と点の数が合わない。直し方: 球は1点、カプセルは2点にする")


def read(text: str, candidate: str) -> Patch:
    try:
        root = jsonvalue.member({"patch": jsonvalue.parse(text)}, "patch")
        if root.get("schema") != SCHEMA:
            raise MalformedJson(f"schema が {SCHEMA} でない。直し方: engine.tuning が書いた patch.json を渡す")
        listed = jsonvalue.member(root, "candidates")
        if listed.get(candidate) is None:
            usable = "、".join(name for name in listed if listed[name] is not None) or "無し"
            raise MalformedJson(
                f"候補 {candidate} が無いか、制約を満たす設定が無い。直し方: 使える候補から選ぶ: {usable}"
            )
        found = jsonvalue.member(listed, candidate)
        for key in ("joints", "colliders"):
            jsonvalue.sequence(found, key)
        return Patch(
            jsonvalue.text(root, "vrm_sha256"),
            tuple(turn(row) for row in jsonvalue.tables(found, "joints")),
            tuple(resize(row) for row in jsonvalue.tables(found, "colliders")),
        )
    except MalformedJson as error:
        raise Rejected(f"パッチを読めない: {error}") from error


def turned(springs: Sequence[Mapping[str, Json]], wanted: Turn) -> tuple[list[Change], list[str]]:
    path = ("springs", wanted.spring, "joints", wanted.joint)
    if not 0 <= wanted.spring < len(springs):
        return [], [f"{where(path[:2])}: 鎖 {wanted.name} が無い"]
    spring = springs[wanted.spring]
    name = avatar.title(spring, f"spring{wanted.spring}")
    if name != wanted.name:
        return [], [f"{where(path[:2])}: 鎖の名前が今 {name}、パッチ {wanted.name}"]
    joints = jsonvalue.tables(spring, "joints")
    if not 0 <= wanted.joint < len(joints):
        return [], [f"{where(path)}: 関節が無い"]
    row = joints[wanted.joint]
    node = jsonvalue.integer(row, "node")
    if node != wanted.node:
        return [], [f"{where(path)}.node: 今 {node}、パッチ {wanted.node}"]
    pairs = [(key, jsonvalue.number(row, key, DEFAULTS[key]), value) for key, value in wanted.values.items()]
    return [Change((*path, key), now, value) for key, now, value in pairs if now != value], []


def resized(colliders: Sequence[Mapping[str, Json]], wanted: Resize) -> tuple[list[Change], list[str]]:
    kind = "sphere" if isinstance(wanted.before.shape, Sphere) else "capsule"
    size = wanted.before.shape.radius
    places = [index for index, row in enumerate(colliders) if avatar.hit(row) == wanted.before]
    if not places:
        return [], [f"colliders: 節 {wanted.before.bone} に、直す前の半径が {size:g} の {kind} が無い"]
    extended = [
        f"{where(('colliders', index))}: {EXTENDED} があり、半径だけを直しても対応する道具では効かない"
        for index in places
        if EXTENDED in (jsonvalue.member(colliders[index], "extensions") if "extensions" in colliders[index] else ())
    ]
    return [Change(("colliders", index, "shape", kind, "radius"), size, wanted.radius) for index in places], extended


def planned(root: Mapping[str, Json], patch: Patch) -> Plan:
    springs, colliders = jsonvalue.tables(root, "springs"), jsonvalue.tables(root, "colliders")
    found = [
        *(turned(springs, wanted) for wanted in patch.joints),
        *(resized(colliders, wanted) for wanted in patch.colliders),
    ]
    return Plan(
        tuple(change for changes, _ in found for change in changes),
        tuple(conflict for _, conflicts in found for conflict in conflicts),
    )


def put(tree: Json, path: Sequence[Step], value: Json) -> Json:
    if not path:
        return value
    step, rest = path[0], path[1:]
    if isinstance(tree, Mapping):
        return {**tree, str(step): put(tree.get(str(step)), rest, value)}
    return [put(item, rest, value) if index == step else item for index, item in enumerate(jsonvalue.items(tree) or ())]


def skipped(text: str, place: int) -> int:
    while text[place] in BLANK:
        place += 1
    return place


def span(text: str, start: int, key: str) -> tuple[int, int]:
    place = skipped(text, start)
    while text[place] != "}":
        name: tuple[object, int] = DECODER.raw_decode(text, skipped(text, place + 1))
        begin = skipped(text, skipped(text, name[1]) + 1)
        value: tuple[object, int] = DECODER.raw_decode(text, begin)
        if name[0] == key:
            return begin, value[1]
        place = skipped(text, value[1])
    raise Rejected(f"JSON に {key} が無い。直し方: 揺れの設定のある VRM 1.0 を渡す")


def rewritten(text: str, root: Json) -> str:
    begin, _ = span(text, 0, "extensions")
    start, end = span(text, begin, avatar.SPRING)
    return text[:start] + json.dumps(root, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + text[end:]


def packed(data: bytes, text: str) -> bytes:
    body = text.rstrip(BLANK).encode("utf-8")
    body += b" " * (-len(body) % 4)
    parts = gltf.chunks(data)
    first = [kind for kind, _ in parts].index(vrm.JSON_CHUNK)
    whole = b"".join(
        struct.pack("<I", len(kept)) + kind + kept
        for kind, kept in ((kind, body if index == first else old) for index, (kind, old) in enumerate(parts))
    )
    return vrm.MAGIC + struct.pack("<II", vrm.CONTAINER, gltf.HEADER + len(whole)) + whole


def springs(data: bytes) -> Mapping[str, Json]:
    root = gltf.opened(data).root
    try:
        extensions = jsonvalue.member(root, "extensions")
        if "VRMC_vrm" not in extensions:
            raise MalformedJson("VRMC_vrm が無い。直し方: VRM 1.0 の形で書き出したファイルを渡す")
        return jsonvalue.member(extensions, avatar.SPRING)
    except MalformedJson as error:
        raise Rejected(f"VRM 1.0 の揺れの設定を読めない: {error}") from error


def settings_sha256(data: bytes) -> str:
    return hashlib.sha256(jsonvalue.canonical(springs(data)).encode("utf-8")).hexdigest()


def listed(lines: Sequence[str]) -> str:
    rest = len(lines) - SHOWN
    return "\n".join((*(f"- {line}" for line in lines[:SHOWN]), *([f"- ほかに {rest} 件"] if rest > 0 else [])))


def applied(data: bytes, patch: Patch, settings: str | None = None) -> bytes:
    root = springs(data)
    try:
        plan = planned(root, patch)
    except MalformedJson as error:
        raise Rejected(f"VRM 1.0 の揺れの設定を読めない: {error}") from error
    name, expected, actual = (
        ("VRM", patch.vrm_sha256, hashlib.sha256(data).hexdigest())
        if settings is None
        else ("元の設定", settings, settings_sha256(data))
    )
    if actual != expected:
        lines = [*plan.conflicts, *(change.shown for change in plan.changes)]
        raise Rejected(
            f"衝突: {name} の SHA-256 が、パッチを作ったときと違うので書かない(今 {actual}、期待 {expected})。"
            "直し方: パッチを作った元の VRM を渡すか、今の VRM で engine.tuning を流し直す。"
            f"パッチが触る箇所の差:\n{listed(lines) if lines else '- 無い(差はほかの箇所にある)'}"
        )
    if plan.conflicts:
        raise Rejected(
            "衝突: パッチの指す箇所が VRM と合わないので書かない。"
            f"直し方: パッチを作った元の VRM と、手で直していない patch.json を渡す。合わない箇所:\n{listed(plan.conflicts)}"
        )
    made: Json = root
    for change in plan.changes:
        made = put(made, change.path, change.after)
    if not plan.changes:
        return data
    text = dict(reversed(gltf.chunks(data)))[vrm.JSON_CHUNK].decode("utf-8")
    return packed(data, rewritten(text, made))


@dataclass
class Options(argparse.Namespace):
    vrm: Path = Path()
    patch: Path = Path()
    out: Path = Path()
    candidate: str = "NSGA-II"
    settings_sha256: str | None = None


def options(arguments: Sequence[str] | None) -> Options:
    parser = argparse.ArgumentParser(
        prog="python -m yurecheck patch",
        description="engine.tuning の patch.json を VRM 1.0 に当て、揺れの設定だけを変えた新しい VRM を書く",
    )
    parser.add_argument("vrm", type=Path, help="元の VRM 1.0 のファイル。書き換えない")
    parser.add_argument("patch", type=Path, help="engine.tuning が書いた patch.json")
    parser.add_argument("--out", required=True, type=Path, help="新しい VRM のファイル。もうあるファイルには書かない")
    parser.add_argument("--candidate", help="当てる候補の名前(既定 NSGA-II)")
    parser.add_argument(
        "--settings-sha256",
        help="VRM 全体の代わりに照合する、元の揺れの設定の SHA-256。揺れの設定のほかだけを変えた VRM に当てるときに使う",
    )
    return parser.parse_args(arguments, Options())


def main(arguments: Sequence[str] | None = None) -> int:
    given = options(arguments)
    try:
        data = given.vrm.read_bytes()
        patch = read(given.patch.read_text(encoding="utf-8"), given.candidate)
        made = applied(data, patch, given.settings_sha256)
        avatar.load(made)
        with given.out.open("xb") as file:
            file.write(made)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    except FileExistsError:
        sys.stderr.write(f"{given.out} がもうある。直し方: --out に、まだ無いファイルの名前を書く\n")
        return 1
    except (OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"ファイルを読み書きできない: {error}。直し方: あるファイルと、書き込めるフォルダを渡す\n")
        return 1
    sys.stdout.write(
        f"{given.out} に書いた\n元の揺れの設定の SHA-256: {settings_sha256(data)}\n"
        f"書いた VRM の SHA-256: {hashlib.sha256(made).hexdigest()}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
