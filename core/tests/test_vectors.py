import math
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ruler import bone, ribbon, rot, vec, vectors
from yurecheck.ruler.vectors import RibbonScenario


def rows(text: str, word: str) -> list[list[str]]:
    return [line.split()[1:] for line in text.splitlines() if line.split()[0] == word]


def values(tokens: list[str]) -> list[float]:
    return [float.fromhex(token) for token in tokens]


NAMES = [
    "abi",
    "bone_buried",
    "bone_centered",
    "bone_collapsed",
    "bone_opposite",
    "bone_swaying",
    "bone_zero_length",
    "job_cloth",
    "job_moving",
    "json_nested",
    "json_numbers",
    "ribbon_cornered",
    "ribbon_falling",
    "ribbon_swinging",
    "sha256",
    "trace_unity",
    "trace_unreal",
]


@pytest.mark.parametrize("name", NAMES)
def test_試験ベクトルのファイルは物差しから作り直した結果と一致する_ベクトルを手で書き換えない(name: str) -> None:
    on_disk = (vectors.DIRECTORY / vectors.file_name(name)).read_bytes()
    assert on_disk == vectors.texts()[name].encode("utf-8")
    assert on_disk.endswith(b"\n")
    assert b"\r" not in on_disk


def test_試験ベクトルの置き場には物差しが作るファイルだけがある_出どころの無い答えを置かない() -> None:
    assert sorted(vectors.texts()) == NAMES
    assert sorted(path.name for path in vectors.DIRECTORY.iterdir()) == [f"{name}.vectors" for name in NAMES]
    assert vectors.texts()["ribbon_falling"] == vectors.ribbon_text(vectors.falling())
    assert vectors.texts()["ribbon_swinging"] == vectors.ribbon_text(vectors.swinging())
    assert vectors.texts()["ribbon_cornered"] == vectors.ribbon_text(vectors.cornered())


def test_試験ベクトルの数は16進の浮動小数で書く_10進の丸めを言語の間に挟まない() -> None:
    assert vectors.numbers(1.0, -0.1, 0.0) == "0x1.0000000000000p+0 -0x1.999999999999ap-4 0x0.0p+0"
    assert vectors.numbers(1.0 / 60.0) == "0x1.1111111111111p-6"
    assert values(vectors.numbers(1e-6, math.pi, -9.80665).split()) == [1e-6, math.pi, -9.80665]


def test_試験ベクトルは設定と初期の位置と刻みごとのピンと答えを決まった順で持つ() -> None:
    scenario = vectors.swinging()
    text = vectors.ribbon_text(scenario)
    lines = text.splitlines()
    assert lines[:5] == [
        "yurecheck.vectors/1.0.0",
        "kind ribbon",
        "dt 0x1.1111111111111p-6",
        "gravity 0x0.0p+0 -0x1.39d013a92a305p+3 0x0.0p+0",
        "iterations 4",
    ]
    assert [line.split()[0] for line in lines[5:26]] == [
        "inverse_mass",
        *["constraint"] * 8,
        *["sphere"] * 2,
        *["position"] * 6,
        "step",
        *["pin"] * 2,
        "expect",
    ]
    assert values(rows(text, "inverse_mass")[0]) == [0.0, 0.0, 1.0, 1.0, 2.0, 0.5]
    assert rows(text, "constraint")[0] == ["0", "2", "0x1.999999999999ap-3", "0x0.0p+0"]
    assert rows(text, "constraint")[7] == ["2", "5", math.sqrt(0.08).hex(), (1e-6).hex()]
    assert values(rows(text, "sphere")[1]) == [-0.1, 1.0, 0.0, 0.1]
    assert values(rows(text, "position")[3]) == [0.2, 1.3, 0.0]
    assert len(rows(text, "step")) == 90
    assert len(rows(text, "pin")) == 180
    assert len(rows(text, "expect")) == 540
    assert rows(text, "pin")[2][0] == "0"
    assert rows(text, "pin")[3][0] == "1"
    assert values(rows(text, "pin")[3][1:]) == list(vectors.swaying(2)[1])


def test_試験ベクトルの答えは物差しを1刻みずつ進めた位置() -> None:
    scenario = vectors.swinging()
    text = vectors.ribbon_text(scenario)
    state = ribbon.at_rest(scenario.start)
    expected = rows(text, "expect")
    for frame, pins in enumerate(scenario.pins):
        state = ribbon.step(scenario.cloth, state, pins, scenario.spheres, scenario.dt)
        for index, position in enumerate(state.positions):
            assert values(expected[frame * 6 + index]) == list(position)


def test_ピンは1秒半に1往復で左右に15cm揺れ奥へ少しずつ動く() -> None:
    assert vectors.swaying(0) == {0: (0.0, 1.5, 0.0), 1: (0.2, 1.5, 0.0)}
    quarter = vectors.swaying(10)
    assert quarter[0] == pytest.approx((0.15, 1.5, 0.0), rel=0, abs=1e-12)
    assert quarter[1] == pytest.approx((0.35, 1.5, 0.02 * 10 / 60), rel=0, abs=1e-12)
    assert vectors.swaying(30)[0] == pytest.approx((-0.15, 1.5, 0.0), rel=0, abs=1e-12)


def test_自由落下のベクトルは解析の答えと一致する_ベクトルの答えを式でも確かめる() -> None:
    text = vectors.ribbon_text(vectors.falling())
    found = [values(row) for row in rows(text, "expect")]
    assert len(found) == 30
    assert rows(text, "pin") == []
    for count, position in enumerate(found, start=1):
        fallen = vectors.DT * vectors.DT * count * (count + 1) / 2.0
        assert position == pytest.approx((0.25, 2.0 - 9.80665 * fallen, -0.5), rel=0, abs=1e-12)


def reached(scenario: RibbonScenario) -> list[ribbon.State]:
    state = ribbon.at_rest(scenario.start)
    found: list[ribbon.State] = []
    for pins in scenario.pins:
        state = ribbon.step(scenario.cloth, state, pins, scenario.spheres, scenario.dt)
        found.append(state)
    return found


def test_揺れる布のベクトルは球との接触と柔らかい拘束の伸びを通る_通らない経路を答えにしない() -> None:
    scenario = vectors.swinging()
    states = reached(scenario)
    touching = [
        (frame, index)
        for frame, state in enumerate(states)
        for index, position in enumerate(state.positions)
        for sphere in scenario.spheres
        if abs(vec.length(vec.sub(position, sphere.center)) - sphere.radius) < 1e-12
    ]
    assert len(touching) >= 10
    assert {index for _, index in touching} >= {3, 5}
    stretched = max(vec.length(vec.sub(state.positions[0], state.positions[3])) for state in states)
    assert stretched > math.sqrt(0.08) + 1e-6
    assert max(abs(state.positions[4][2]) for state in states) > 1e-3


def test_規則のベクトルは重なった頂点と両端がピンの拘束と球の中心の頂点を通る() -> None:
    scenario = vectors.cornered()
    first = reached(scenario)[0]
    assert first.positions[0] == (0.0, 0.0, 0.0)
    assert first.positions[1] == (0.0, 2.0, 0.0)
    assert first.positions[5] == (2.0, 2.25, 2.0)
    assert first.positions[2] != first.positions[3]
    assert scenario.start[2] == scenario.start[3]
    assert all(math.isfinite(part) for position in first.positions for part in position)
    assert vec.length(vec.sub(first.positions[4], (1.0, 1.0, 1.0))) >= 0.25
    assert len(scenario.pins) == 3


def test_ベクトルのファイルはLFの改行で書き出し書いたパスを返す(tmp_path: Path) -> None:
    written = vectors.write_all(tmp_path / "out", {"one": "first\nline\n", "two": "second\n"})
    assert [path.name for path in written] == ["one.vectors", "two.vectors"]
    assert written[0].read_bytes() == b"first\nline\n"
    assert written[1].read_bytes() == b"second\n"
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["one.vectors", "two.vectors"]


def kinds(text: str) -> list[str]:
    return [line.split()[0] for line in text.splitlines()]


def test_骨の試験ベクトルは関節と最初の先端と刻みごとの親と中心とコライダーと答えを決まった順で持つ() -> None:
    text = vectors.bone_text(vectors.tossed())
    lines = text.splitlines()
    assert lines[:3] == ["yurecheck.vectors/1.0.0", "kind bone", "dt 0x1.1111111111111p-6"]
    assert kinds(text)[3:26] == [
        *["joint"] * 4,
        *["tail"] * 3,
        "step",
        "driver",
        "center",
        "sphere",
        "capsule",
        *["expect_rotation"] * 4,
        *["expect_position"] * 4,
        *["expect_tail"] * 3,
    ]
    assert kinds(text).count("step") == 120
    assert len(lines) == 10 + 120 * 16
    first = values(rows(text, "joint")[1])
    assert first[:3] == [0.0, -0.12, 0.01]
    assert first[3:7] == pytest.approx([math.sin(0.1), 0.0, 0.0, math.cos(0.1)], rel=0, abs=1e-16)
    assert first[7:] == [0.02, 0.6, 0.4, 0.0, -1.0, 0.0, 0.3]
    assert values(rows(text, "joint")[2])[7:] == [0.015, 0.2, 0.5, 0.1, -1.0, 0.0, 0.2]
    assert values(rows(text, "sphere")[0]) == [0.05, 1.3, 0.0, 0.06]
    assert values(rows(text, "capsule")[5]) == [-0.15, 1.25, -0.1, -0.15, 1.25, 0.1, 0.04]
    assert values(rows(text, "center")[7]) == [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    assert values(rows(text, "driver")[1]) == [*vectors.carried(2).position, *vectors.carried(2).rotation]
    start = bone.start(vectors.strand(), vectors.carried(0), bone.WORLD)
    assert values(rows(text, "tail")[2]) == [*start.previous[2], *start.current[2]]


def test_骨の試験ベクトルの答えは物差しを1刻みずつ進めた回転と位置と先端() -> None:
    scenario = vectors.centered()
    text = vectors.bone_text(scenario)
    tails = scenario.tails
    for count, frame in enumerate(scenario.frames):
        tails, pose = bone.step(scenario.chain, tails, frame.driver, frame.center, frame.colliders, scenario.dt)
        assert values(rows(text, "expect_rotation")[count * 4 + 1]) == list(pose.rotations[1])
        assert values(rows(text, "expect_position")[count * 4 + 3]) == list(pose.positions[3])
        assert values(rows(text, "expect_tail")[count * 3 + 2]) == list(tails.current[2])
    assert len(scenario.frames) == 60
    assert kinds(text).count("sphere") + kinds(text).count("capsule") == 0
    assert values(rows(text, "center")[9]) == [*vectors.anchored(10).position, *vectors.anchored(10).rotation]


def test_動く親は左右と上下に揺れながら前へ進み首を振る_中心は親の足元に付いて回る() -> None:
    assert vectors.carried(0) == bone.Rigid((0.0, 0.0, 0.0), rot.IDENTITY)
    moved = vectors.carried(15)
    assert moved.position == pytest.approx(
        (0.2 * math.sin(0.4 * math.pi), 0.05 * math.sin(0.8 * math.pi), 0.025), rel=0, abs=1e-15
    )
    angle = 0.6 * math.sin(0.25 * math.pi)
    assert moved.rotation == pytest.approx((0.0, math.sin(angle / 2), 0.0, math.cos(angle / 2)), rel=0, abs=1e-15)
    assert vectors.anchored(15) == bone.Rigid((moved.position[0], 0.0, moved.position[2]), moved.rotation)


def test_軸と角度から作る四元数は右手系で半分の角度の正弦と余弦を持つ() -> None:
    found = vectors.turned((0.0, 0.0, 1.0), math.pi / 2.0)
    assert found == pytest.approx((0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)), rel=0, abs=1e-15)
    assert rot.rotate(found, (1.0, 0.0, 0.0)) == pytest.approx((0.0, 1.0, 0.0), rel=0, abs=1e-15)
    assert vectors.turned((1.0, 2.0, -3.0), 0.0) == (0.0, 0.0, -0.0, 1.0)


def frames_of(scenario: vectors.BoneScenario) -> list[tuple[bone.Tails, bone.Pose]]:
    tails = scenario.tails
    found: list[tuple[bone.Tails, bone.Pose]] = []
    for frame in scenario.frames:
        tails, pose = bone.step(scenario.chain, tails, frame.driver, frame.center, frame.colliders, scenario.dt)
        found.append((tails, pose))
    return found


def changed_from(scenario: vectors.BoneScenario, kept: type[bone.Sphere] | type[bone.Capsule]) -> int | None:
    bare = replace(scenario, frames=tuple(replace(frame, colliders=()) for frame in scenario.frames))
    only = replace(
        scenario,
        frames=tuple(
            replace(frame, colliders=tuple(found for found in frame.colliders if isinstance(found, kept)))
            for frame in scenario.frames
        ),
    )
    pairs = zip(frames_of(only), frames_of(bare), strict=True)
    return next((count for count, (hit, free) in enumerate(pairs) if hit[0] != free[0]), None)


def test_揺れる骨のベクトルは球とカプセルの両方に当たる_当たらない経路を答えにしない() -> None:
    scenario = vectors.tossed()
    assert changed_from(scenario, bone.Sphere) == 0
    assert changed_from(scenario, bone.Capsule) == 50
    assert [type(found) for found in scenario.frames[0].colliders] == [bone.Sphere, bone.Capsule]


def test_規則のベクトルは向きの決まらない場合をそれぞれ通る() -> None:
    turned_back = frames_of(vectors.opposite())
    assert len(turned_back) == 2
    assert turned_back[0][1].rotations[0] == (0.0, 0.0, 1.0, 0.0)
    assert turned_back[1][0].current[0] == (0.0, 1.0, 0.0)
    folded = frames_of(vectors.collapsed())
    assert vectors.collapsed().tails == bone.Tails(((0.0, 0.0, 0.0),), ((0.0, 0.0, 0.0),))
    assert folded[0][0].current[0] == pytest.approx((1.0, 0.0, 0.0), rel=0, abs=1e-15)
    assert folded[0][1].rotations[0] == pytest.approx((0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)), rel=0, abs=1e-15)
    short = frames_of(vectors.zero_length())
    assert len(short) == 3
    assert short[2][1].positions[0] == short[2][1].positions[1]
    assert short[2][0].current[1][1] > 0.01
    sunk = frames_of(vectors.buried())
    assert [tails.current[0] for tails, _ in sunk] == [(0.0, -1.0, 0.0)] * 4
    text = vectors.bone_text(vectors.buried())
    assert [word for word in kinds(text) if word in {"sphere", "capsule"}] == ["sphere", "capsule", "sphere", "capsule"]
    assert values(rows(text, "capsule")[0]) == [0.0, -1.0, 0.0, 0.0, -1.0, 0.0, 0.25]
    assert values(rows(text, "sphere")[1]) == [0.0, -1.0, 0.0, 0.5]
