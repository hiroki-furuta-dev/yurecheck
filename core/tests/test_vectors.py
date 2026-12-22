import math
from pathlib import Path

import pytest
from yurecheck.ruler import ribbon, vec, vectors
from yurecheck.ruler.vectors import RibbonScenario


def rows(text: str, word: str) -> list[list[str]]:
    return [line.split()[1:] for line in text.splitlines() if line.split()[0] == word]


def values(tokens: list[str]) -> list[float]:
    return [float.fromhex(token) for token in tokens]


@pytest.mark.parametrize("name", ["ribbon_falling", "ribbon_swinging", "ribbon_cornered"])
def test_試験ベクトルのファイルは物差しから作り直した結果と一致する_ベクトルを手で書き換えない(name: str) -> None:
    on_disk = (vectors.DIRECTORY / vectors.file_name(name)).read_bytes()
    assert on_disk == vectors.ribbon_text(vectors.scenarios()[name]).encode("utf-8")
    assert on_disk.endswith(b"\n")
    assert b"\r" not in on_disk


def test_試験ベクトルの置き場には物差しが作るファイルだけがある_出どころの無い答えを置かない() -> None:
    expected = sorted(vectors.file_name(name) for name in vectors.scenarios())
    assert sorted(path.name for path in vectors.DIRECTORY.iterdir()) == expected
    assert expected == ["ribbon_cornered.vectors", "ribbon_falling.vectors", "ribbon_swinging.vectors"]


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
    found = {"one": vectors.falling(), "two": vectors.cornered()}
    written = vectors.write_all(tmp_path / "out", found)
    assert [path.name for path in written] == ["one.vectors", "two.vectors"]
    assert written[0].read_bytes() == vectors.ribbon_text(vectors.falling()).encode("utf-8")
    assert written[1].read_bytes() == vectors.ribbon_text(vectors.cornered()).encode("utf-8")
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["one.vectors", "two.vectors"]
