import hashlib
import json
import struct
from collections.abc import Mapping
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
from yurecheck.assets import avatar, clips, gltf, patch
from yurecheck.assets.avatar import Hit
from yurecheck.assets.patch import Patch, Resize, Turn
from yurecheck.engine import denting, tuning
from yurecheck.engine.tuning import Bench, Sampling
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.ruler.bone import Capsule, Sphere
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.manifest import Rejected

BALL: Json = {"node": 1, "shape": {"sphere": {"offset": [0.0, 0.2, 0.0], "radius": 0.1}}}
PILL: Json = {"node": 2, "shape": {"capsule": {"offset": [0, 0, 0], "radius": 0.08, "tail": [0.0, 0.1, 0.0]}}}
FAR: Json = {"node": 0, "shape": {"sphere": {"radius": 0.05}}, "extras": {"残す": 1.50}}
ODD = '"VRMC_materials_mtoon" : {"z": 1.0e-3, "a" :[1.50, 2E1], "名前": "\\u3042}"}'


def rows(names: Mapping[int, Json]) -> Json:
    return [
        {"node": node, "hitRadius": 0.02, "gravityPower": 1, "stiffness": 0.5, **extra(names, node)}
        for node in humanoid.CHAIN
    ]


def extra(names: Mapping[int, Json], node: int) -> Mapping[str, Json]:
    return jsonvalue.table(names.get(node)) or {}


def built(springs: Json, colliders: Json, tail: bytes = b"") -> bytes:
    file = gltf.opened(dress.glb(0.25, 0.5, 0.4))
    extensions = jsonvalue.member(file.root, "extensions")
    bouncing: Json = {
        "specVersion": "1.0",
        "colliders": colliders,
        "colliderGroups": [{"name": "体", "colliders": [0, 1]}, {"colliders": [2]}],
        "springs": springs,
    }
    first, second = (json.dumps(part, ensure_ascii=False) for part in (extensions["VRMC_vrm"], bouncing))
    rest = {key: value for key, value in file.root.items() if key != "extensions"}
    head = json.dumps(rest, ensure_ascii=False, indent=1).rstrip().removesuffix("}")
    whole = f'{head}, "extensions" : {{ {ODD}, "VRMC_vrm": {first},\n "VRMC_springBone" :{second} }}, "extras":{{"x": 1.0}} }}'
    text = whole.encode("utf-8")
    parts = [(b"JSON", text + b" " * (-len(text) % 4)), (b"BIN\0", file.binary)]
    body = b"".join(
        struct.pack("<I", len(data)) + kind + data for kind, data in [*parts, *([(b"XTRA", tail)] if tail else [])]
    )
    return b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body


SPRINGS: Json = [
    {"name": "hair", "joints": rows({humanoid.CHAIN[1]: {"extras": {"memo": "先"}}}), "colliderGroups": [0]},
    {"joints": [{"node": node} for node in humanoid.CHAIN[:3]], "colliderGroups": [1]},
]
DATA = built(SPRINGS, [BALL, PILL, FAR], b"abcd")
SHA256 = hashlib.sha256(DATA).hexdigest()
VALUES = {"stiffness": 2.0, "dragForce": 0.75, "gravityPower": 0.5, "hitRadius": 0.03}
TURN = Turn(0, "hair", 1, humanoid.CHAIN[1], VALUES)
SMALLER = Resize(Hit(1, Sphere((0.0, 0.2, 0.0), 0.1)), 0.09)
LONGER = Resize(Hit(2, Capsule((0.0, 0.0, 0.0), (0.0, 0.1, 0.0), 0.08)), 0.1)
PATCH = Patch(SHA256, (TURN,), (SMALLER, LONGER))


def texts(data: bytes) -> str:
    return gltf.chunks(data)[0][1].decode("utf-8")


def cut(text: str) -> tuple[str, str]:
    begin, _ = patch.span(text, 0, "extensions")
    start, end = patch.span(text, begin, "VRMC_springBone")
    return text[:start], text[end:].rstrip()


def test_読み戻すと_指した関節とコライダーだけが期待の値になる() -> None:
    before, after = avatar.load(DATA), avatar.load(patch.applied(DATA, PATCH))
    joints = after.strands[0].chain.joints
    changed = joints[1]
    assert (changed.stiffness, changed.drag_force, changed.gravity_power, changed.hit_radius) == (2.0, 0.75, 0.5, 0.03)
    old = before.strands[0].chain.joints
    assert (joints[0], joints[2:]) == (old[0], old[2:])
    assert replace(changed, stiffness=0.5, drag_force=0.5, gravity_power=1.0, hit_radius=0.02) == old[1]
    assert [hit.shape.radius for hit in after.strands[0].hits] == [0.09, 0.1]
    assert after.strands[1] == before.strands[1]
    assert (after.nodes, after.humanoid) == (before.nodes, before.humanoid)


def test_揺れの設定のほかは_1バイトも変えない() -> None:
    made = patch.applied(DATA, PATCH)
    old, new = gltf.chunks(DATA), gltf.chunks(made)
    assert [kind for kind, _ in new] == [b"JSON", b"BIN\0", b"XTRA"]
    assert new[1:] == old[1:] and len(old[1][1]) > 1000
    assert cut(texts(made)) == cut(texts(DATA))
    assert ODD in cut(texts(made))[0]
    assert len(made) % 4 == 0 and len(new[0][1]) % 4 == 0
    assert len(made) == struct.unpack("<I", made[8:12])[0]
    for one, other in zip(avatar.load(DATA).worn, avatar.load(made).worn, strict=True):
        assert (one.mesh, one.bones, one.binds) == (other.mesh, other.bones, other.binds)
        pairs = (
            (one.points, other.points),
            (one.joints, other.joints),
            (one.weights, other.weights),
            (one.triangles, other.triangles),
        )
        assert [arrays.same_bits(first, second) for first, second in pairs] == [True] * 4


def test_揺れの設定の中の_指していない項目は残る() -> None:
    found = patch.springs(patch.applied(DATA, PATCH))
    (hair, plain), colliders = jsonvalue.tables(found, "springs"), jsonvalue.tables(found, "colliders")
    assert jsonvalue.tables(hair, "joints")[1] == {"node": humanoid.CHAIN[1], "extras": {"memo": "先"}, **VALUES}
    assert jsonvalue.tables(plain, "joints") == tuple({"node": node} for node in humanoid.CHAIN[:3])
    assert colliders[2] == FAR
    assert found["colliderGroups"] == patch.springs(DATA)["colliderGroups"]


def test_省いた値は仕様の既定値と比べ_違う値だけを書く() -> None:
    turn = Turn(1, "spring1", 0, humanoid.CHAIN[0], {**patch.DEFAULTS, "stiffness": 3.0})
    found = patch.springs(patch.applied(DATA, Patch(SHA256, (turn,), ())))
    assert jsonvalue.tables(jsonvalue.tables(found, "springs")[1], "joints")[0] == {
        "node": humanoid.CHAIN[0],
        "stiffness": 3.0,
    }
    same = replace(turn, values=patch.DEFAULTS)
    assert patch.applied(DATA, Patch(SHA256, (same,), ())) == DATA


def test_元のVRMのハッシュが違えば_差を示して書かない() -> None:
    with pytest.raises(Rejected) as caught:
        patch.applied(DATA, replace(PATCH, vrm_sha256="0" * 64))
    told = str(caught.value)
    assert told.startswith(
        f"衝突: VRM の SHA-256 が、パッチを作ったときと違うので書かない(今 {SHA256}、期待 {'0' * 64})。直し方: "
    )
    assert told.splitlines()[1:] == [
        "- springs[0].joints[1].stiffness: 今 0.5、パッチ 2",
        "- springs[0].joints[1].dragForce: 今 0.5、パッチ 0.75",
        "- springs[0].joints[1].gravityPower: 今 1、パッチ 0.5",
        "- springs[0].joints[1].hitRadius: 今 0.02、パッチ 0.03",
        "- colliders[0].shape.sphere.radius: 今 0.1、パッチ 0.09",
        "- colliders[1].shape.capsule.radius: 今 0.08、パッチ 0.1",
    ]
    with pytest.raises(Rejected, match=r"- 無い\(差はほかの箇所にある\)$"):
        patch.applied(DATA, Patch("0" * 64, (), ()))


def test_差が多ければ_10件と残りの数を示す() -> None:
    assert patch.listed([str(number) for number in range(12)]).splitlines()[-2:] == ["- 9", "- ほかに 2 件"]
    assert patch.listed([str(number) for number in range(10)]).splitlines()[-1] == "- 9"


def test_元の設定のハッシュを指定すれば_揺れの設定が同じ別のVRMに当たる() -> None:
    other = built(SPRINGS, [BALL, PILL, FAR])
    given = patch.settings_sha256(DATA)
    assert other != DATA and patch.settings_sha256(other) == given
    with pytest.raises(Rejected, match=r"^衝突: VRM の SHA-256"):
        patch.applied(other, PATCH)
    assert avatar.load(patch.applied(other, PATCH, given)).strands == avatar.load(patch.applied(DATA, PATCH)).strands
    edited = built(SPRINGS, [BALL, PILL, {**(jsonvalue.table(FAR) or {}), "node": 3}])
    with pytest.raises(Rejected, match=r"^衝突: 元の設定 の SHA-256"):
        patch.applied(edited, PATCH, given)


@pytest.mark.parametrize(
    ("wanted", "told"),
    [
        (replace(TURN, spring=2), "springs[2]: 鎖 hair が無い"),
        (replace(TURN, spring=-1), "springs[-1]: 鎖 hair が無い"),
        (replace(TURN, name="tail"), "springs[0]: 鎖の名前が今 hair、パッチ tail"),
        (replace(TURN, joint=4), "springs[0].joints[4]: 関節が無い"),
        (replace(TURN, node=7), f"springs[0].joints[1].node: 今 {humanoid.CHAIN[1]}、パッチ 7"),
        (
            replace(SMALLER, before=Hit(1, Sphere((0.0, 0.2, 0.0), 0.11))),
            "colliders: 節 1 に、直す前の半径が 0.11 の sphere が無い",
        ),
    ],
)
def test_指す箇所が合わなければ_ハッシュが合っても書かない(wanted: Turn | Resize, told: str) -> None:
    given = Patch(SHA256, (wanted,), ()) if isinstance(wanted, Turn) else Patch(SHA256, (), (wanted,))
    with pytest.raises(Rejected) as caught:
        patch.applied(DATA, given)
    assert str(caught.value).splitlines()[1:] == [f"- {told}"]


def test_拡張の当たり判定の付いたコライダーは_半径だけでは効かないので書かない() -> None:
    ball = {**(jsonvalue.table(BALL) or {}), "extensions": {patch.EXTENDED: {"specVersion": "1.0"}}}
    data = built(SPRINGS, [ball, PILL, FAR])
    given = replace(PATCH, vrm_sha256=hashlib.sha256(data).hexdigest())
    with pytest.raises(Rejected, match=r"colliders\[0\]: VRMC_springBone_extended_collider があり"):
        patch.applied(data, given)
    assert avatar.load(patch.applied(data, replace(given, colliders=(LONGER,)))).strands[0].hits[1].shape.radius == 0.1


def test_揺れの設定の無いファイルとVRMでないファイルは拒む() -> None:
    whole = gltf.opened(DATA).root
    vrm_only: Json = {"VRMC_vrm": jsonvalue.member(whole, "extensions")["VRMC_vrm"]}
    for extensions, why in ((vrm_only, "VRMC_springBone が表でない"), ({}, "VRMC_vrm が無い")):
        text = json.dumps({**whole, "extensions": extensions})
        with pytest.raises(Rejected, match=rf"揺れの設定を読めない: {why}.*直し方: "):
            patch.springs(patch.packed(DATA, text))


def ruled() -> Thresholds:
    lines = thresholds.load()
    spacing = replace(lines.entries[denting.SPACING], value=0.03)
    return Thresholds({**lines.entries, denting.SPACING: spacing})


@cache
def benched() -> Bench:
    found = avatar.load(DATA)
    groups = tuning.grouped(found, ["hair"])
    clip = clips.clip(found, "head_turn", 25, 3.0)
    stage = tuning.stage(found, groups, [clip], Sampling(75, 75), ruled())
    return Bench(stage, tuning.space(found, groups), ())


SETTING = (2.0, 0.7, 0.5, 1.5, 0.9)


def written(sha256: str = SHA256) -> str:
    candidates: Json = {"NSGA-II": tuning.patch(benched(), SETTING), "乱択": None}
    return jsonvalue.canonical({"schema": tuning.SCHEMA, "vrm_sha256": sha256, "candidates": candidates})


def test_tuningのパッチを当てて読み戻すと_tuningが測った設定と全部一致する() -> None:
    given = benched()
    wanted = tuning.applied(
        given.stage.found,
        given.stage.groups,
        {knob.name: value for knob, value in zip(given.space.knobs, SETTING, strict=True)},
    )
    found = avatar.load(patch.applied(DATA, patch.read(written(), "NSGA-II")))
    assert found.strands == wanted.strands != given.stage.found.strands
    assert patch.SCHEMA == tuning.SCHEMA


def test_無い候補と設定の無い候補は_使える候補を示して拒む() -> None:
    for name in ("乱択", "other"):
        with pytest.raises(Rejected, match=rf"候補 {name} が無いか.*直し方: 使える候補から選ぶ: NSGA-II$"):
            patch.read(written(), name)


JOINT: Mapping[str, Json] = {"spring": 0, "spring_name": "hair", "joint": 1, "node": 20, **VALUES}
ROUND: Mapping[str, Json] = {
    "node": 1,
    "shape": "sphere",
    "points": [[0, 0.2, 0]],
    "radius_before": 0.1,
    "radius": 0.09,
}


def text_of(joint: Json, collider: Json, schema: str = tuning.SCHEMA) -> str:
    return jsonvalue.canonical(
        {"schema": schema, "vrm_sha256": SHA256, "candidates": {"a": {"joints": [joint], "colliders": [collider]}}}
    )


def test_パッチの行を読む_範囲の端の値も通す() -> None:
    assert patch.read(text_of(JOINT, ROUND), "a") == Patch(SHA256, (TURN,), (SMALLER,))
    edge = {"stiffness": 0, "dragForce": 1, "gravityPower": -1, "hitRadius": 0}
    assert patch.read(text_of({**JOINT, **edge}, {**ROUND, "radius": 0}), "a").joints[0].values == edge


@pytest.mark.parametrize(
    ("joint", "collider", "why"),
    [
        ({**JOINT, "dragForce": 1.01}, ROUND, "関節の値が範囲の外"),
        ({**JOINT, "stiffness": -0.1}, ROUND, "関節の値が範囲の外"),
        ({**JOINT, "hitRadius": -0.1}, ROUND, "関節の値が範囲の外"),
        ({key: value for key, value in JOINT.items() if key != "hitRadius"}, ROUND, "hitRadius が無い"),
        (JOINT, {**ROUND, "radius": -0.1}, "コライダーの半径が負"),
        (JOINT, {**ROUND, "shape": "capsule"}, "コライダーの形と点の数が合わない"),
        (JOINT, {**ROUND, "shape": "plane"}, "コライダーの形と点の数が合わない"),
        (JOINT, {**ROUND, "points": [[0, 0, 0], [0, 0, 0]]}, "コライダーの形と点の数が合わない"),
    ],
)
def test_使えない行のあるパッチは拒む(joint: Json, collider: Json, why: str) -> None:
    with pytest.raises(Rejected, match=rf"パッチを読めない: {why}.*直し方: "):
        patch.read(text_of(joint, collider), "a")


def test_別の形のファイルはパッチとして読まない() -> None:
    with pytest.raises(Rejected, match=r"schema が yurecheck.tuning/1.0.0 でない。直し方: "):
        patch.read(text_of(JOINT, ROUND, "other"), "a")
    empty = jsonvalue.canonical({"schema": tuning.SCHEMA, "vrm_sha256": SHA256, "candidates": {"a": {}}})
    with pytest.raises(Rejected, match=r"joints が配列でない。直し方: "):
        patch.read(empty, "a")


def test_入口は新しいファイルに書き_もうあるファイルと元のファイルは変えない(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    source, given, out = tmp_path / "a.vrm", tmp_path / "patch.json", tmp_path / "b.vrm"
    source.write_bytes(DATA)
    given.write_text(written(), encoding="utf-8")
    common = [str(source), str(given), "--out"]
    assert patch.main([*common, str(out)]) == 0
    made = out.read_bytes()
    assert made == patch.applied(DATA, patch.read(written(), "NSGA-II")) != DATA
    assert capfd.readouterr().out == (
        f"{out} に書いた\n元の揺れの設定の SHA-256: {patch.settings_sha256(DATA)}\n"
        f"書いた VRM の SHA-256: {hashlib.sha256(made).hexdigest()}\n"
    )
    for target in (out, source):
        assert patch.main([*common, str(target)]) == 1
        assert "がもうある。直し方: " in capfd.readouterr().err
    assert (source.read_bytes(), out.read_bytes()) == (DATA, made)


def test_入口は衝突と読めないファイルで_何も書かずに終わる(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    source, given, out = tmp_path / "a.vrm", tmp_path / "patch.json", tmp_path / "b.vrm"
    source.write_bytes(DATA)
    given.write_text(written("0" * 64), encoding="utf-8")
    common = [str(source), str(given), "--out", str(out)]
    assert patch.main(common) == 1
    assert capfd.readouterr().err.startswith("衝突: VRM の SHA-256")
    assert patch.main([*common, "--candidate", "乱択"]) == 1
    assert "候補 乱択 が無いか" in capfd.readouterr().err
    assert patch.main([str(tmp_path / "none.vrm"), *common[1:]]) == 1
    assert "ファイルを読み書きできない" in capfd.readouterr().err
    assert not out.exists()
    assert patch.main([*common, "--settings-sha256", patch.settings_sha256(DATA)]) == 0
    assert out.exists()
