import re
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.engine import job
from yurecheck.engine.job import ChainJoint, JobBone, JobMesh, Tick, Tool
from yurecheck.ext import tokens
from yurecheck.ruler.bone import Joint, Rigid
from yurecheck.ruler.rot import IDENTITY
from yurecheck.synthetic import jobs
from yurecheck.trace import manifest, store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Status

JOINT = Joint((1.0, 2.0, 3.0), (4.0, 5.0, 6.0, 7.0), 8.0, 9.0, 10.0, (11.0, 12.0, 13.0), 14.0)

CIRCULAR = "骨の親をたどると同じ骨に戻る。直し方: 親をたどると、親の無い骨(親は -1)で必ず終わるようにする"
UNREAD = "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける"
KNOBBED = "道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く"
BONELESS = "骨が無い。直し方: 骨を1つ以上書く"
TWINS = "同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く"
UNMATCHED = "道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く"


def test_仕事のファイルは版と欄と素材と道具と刻みと骨の順に並べる() -> None:
    small = replace(
        jobs.moving(),
        sections={"run": {"kind": "trace", "seed": 0.5}},
        asset_file="a.vrm",
        asset_sha256="ab" * 32,
        tool=Tool.REFERENCE,
        bones=(JobBone("root", -1), JobBone("tip", 0)),
        chain=(ChainJoint(1, JOINT),),
        meshes=(JobMesh("body", "m"),),
        ticks=(
            Tick({}, check=True, knobs={1: JOINT}),
            Tick({1: Rigid((1.0, 0.0, -2.0), IDENTITY), 0: Rigid((0.0, 0.0, 0.0), IDENTITY)}, True, True),
        ),
    )
    zero, one = "0000000000000000", "3ff0000000000000"
    assert job.text(small).splitlines() == [
        "yurecheck.job/1.1.0",
        "section run",
        "table",
        "key x6b696e64",
        "text x7472616365",
        "key x73656564",
        "double 3fe0000000000000",
        "end",
        f"asset x612e76726d {'ab' * 32}",
        "tool reference",
        "dt 1 60",
        "bone x726f6f74 -1",
        "bone x746970 0",
        f"joint 1 {job.doubles(*map(float, range(1, 15)))}",
        "mesh body x6d",
        "tick check",
        f"knob 1 {job.doubles(*map(float, range(1, 15)))}",
        "tick reset teleport",
        f"pose 0 {zero} {zero} {zero} {zero} {zero} {zero} {one}",
        f"pose 1 {one} {zero} c000000000000000 {zero} {zero} {zero} {one}",
    ]


def test_仕事のファイルの数はビット列で書く_読み手に10進の丸めを持ち込まない() -> None:
    assert tokens.bits(-0.0) == "8000000000000000"
    assert tokens.bit_words([0.1, 2, "number 1"]) == [
        "list",
        "double 3fb999999999999a",
        "integer 2",
        "text x6e756d6265722031",
        "end",
    ]


NAMES = (
    *("off", "reference", "univrm", "kawaii", "unity_cloth", "magicacloth2_bone", "magicacloth2_mesh"),
    *("anim_dynamics", "chaos_cloth", "chiffon", "physbone"),
)
READERS = ("dotnet/Yurecheck.Trace/JobReader.cs", "native/src/job.cpp")
LISTED = re.compile(r"\b(?:Tools|TOOLS) = [^;]*?\{([^}]*)\}")


@pytest.mark.parametrize("name", NAMES)
def test_道具の名前は仕事のファイルに書いて読み戻すと同じ道具になる(name: str) -> None:
    chain = (ChainJoint(1, JOINT),) if name == "reference" else ()
    lines = job.text(replace(jobs.moving(), tool=Tool(name), chain=chain)).splitlines()
    (word,) = [line.removeprefix("tool ") for line in lines if line.startswith("tool ")]
    assert (word, Tool(word)) == (name, Tool(name))


@pytest.mark.parametrize("name", ["", "chaos", "PhysBone", "magicacloth2"])
def test_知らない名前は道具にならない(name: str) -> None:
    with pytest.raises(ValueError, match="is not a valid Tool"):
        Tool(name)


@pytest.mark.parametrize("path", READERS)
def test_道具の名前はPythonとCSharpとCppで同じ並び_片方だけに足さない(path: str) -> None:
    found = LISTED.search((manifest.SCHEMAS.parent / path).read_text(encoding="utf-8"))
    assert found is not None
    assert tuple(re.findall(r'"([^"]*)"', found[1])) == tuple(map(str, Tool)) == NAMES


def test_流せない仕事はファイルにしない() -> None:
    good = jobs.moving()
    for broken, problem in (
        (replace(good, bones=(*good.bones[:3], JobBone("left", 0))), "同じ名前の骨がある"),
        (replace(good, ticks=(Tick({4: Rigid((0.0, 0.0, 0.0), IDENTITY)}),)), "骨の番号が 0〜3 の外にある"),
        (replace(good, tool=Tool.REFERENCE, chain=(ChainJoint(-1, JOINT),)), "骨の番号が 0〜3 の外にある"),
        (replace(good, ticks=()), "刻みが無い"),
        (replace(good, meshes=(JobMesh("body", "m"),)), "頂点を読む刻みとメッシュの有無が合わない"),
        (replace(good, ticks=(Tick({}, check=True),)), "頂点を読む刻みとメッシュの有無が合わない"),
        (replace(good, tool=Tool.REFERENCE), f"仕事のファイルを書けない: {UNMATCHED}$"),
        (replace(good, chain=(ChainJoint(1, JOINT),)), f"仕事のファイルを書けない: {UNMATCHED}$"),
        (replace(good, ticks=(Tick({}, knobs={1: JOINT}),)), "道具の無い仕事につまみがある"),
        (replace(good, tool=Tool.UNIVRM, ticks=(Tick({}, knobs={4: JOINT}),)), "骨の番号が 0〜3 の外にある"),
    ):
        with pytest.raises(Rejected, match=problem):
            job.text(broken)


@pytest.mark.parametrize(
    "parents",
    [
        (0, 0, 0, 0),
        (0, -1, -1, -1),
        (-1, 1, 0, 0),
        (-1, 0, 0, 3),
        (-1, 2, 1, 0),
        (-1, 0, 3, 2),
        (-1, 2, 3, 1),
        (1, 2, 0, -1),
    ],
)
def test_親をたどると同じ骨に戻る仕事はファイルにしない(parents: tuple[int, ...]) -> None:
    good = jobs.moving()
    bones = tuple(JobBone(bone.name, parent) for bone, parent in zip(good.bones, parents, strict=True))
    with pytest.raises(Rejected, match=f"^仕事のファイルを書けない: {re.escape(CIRCULAR)}$"):
        job.text(replace(good, bones=bones))


@pytest.mark.parametrize("parent", [-2, 4])
def test_親の番号が骨の一覧の外にある仕事はファイルにしない(parent: int) -> None:
    good = jobs.moving()
    assert job.problem(replace(good, bones=(*good.bones[:3], JobBone("front", parent)))) == (
        "骨の番号が 0〜3 の外にある。直し方: 骨の一覧にある番号を書く(親の無い骨の親は -1)"
    )


@pytest.mark.parametrize("parents", [(-1, -1, -1, -1), (-1, 0, 1, 2), (1, 2, 3, -1), (-1, 3, 3, 0)])
def test_親が一覧の後ろにあっても根で終わる仕事は循環と呼ばない(parents: tuple[int, ...]) -> None:
    assert not job.circular(parents)


@pytest.mark.parametrize("path", READERS)
def test_親の循環と頂点とつまみの拒否の文言は3言語で同じ(path: str) -> None:
    good = jobs.moving()
    looped = replace(good, bones=(JobBone("root", 0),), ticks=(Tick({}),))
    knobbed = replace(good, ticks=(Tick({}, knobs={1: JOINT}),))
    assert job.problem(looped) == CIRCULAR
    assert job.problem(replace(good, meshes=(JobMesh("body", "m"),))) == UNREAD
    assert job.problem(knobbed) == KNOBBED
    source = (manifest.SCHEMAS.parent / path).read_text(encoding="utf-8")
    assert [f'"{wording}"' in source for wording in (CIRCULAR, UNREAD, KNOBBED)] == [True] * 3


@pytest.mark.parametrize("ticks", [(Tick({}),), (Tick({0: Rigid((0.0, 0.0, 0.0), IDENTITY)}),)])
def test_骨が1本も無い仕事はファイルにしない(ticks: tuple[Tick, ...]) -> None:
    with pytest.raises(Rejected, match=f"^仕事のファイルを書けない: {re.escape(BONELESS)}$"):
        job.text(replace(jobs.moving(), bones=(), ticks=ticks))


@pytest.mark.parametrize("kinds", [("body", "body"), ("body", "spring", "body"), ("spring", "body", "body")])
def test_同じ種類のメッシュが2つ以上ある仕事はファイルにしない(kinds: tuple[str, ...]) -> None:
    good = replace(jobs.moving(), ticks=(Tick({}, check=True),))
    meshes = tuple(JobMesh(kind, f"m{place}") for place, kind in enumerate(kinds))
    with pytest.raises(Rejected, match=f"^仕事のファイルを書けない: {re.escape(TWINS)}$"):
        job.text(replace(good, meshes=meshes))
    assert job.problem(replace(good, meshes=(JobMesh("body", "m"), JobMesh("spring", "m")))) is None


@pytest.mark.parametrize("path", READERS)
def test_骨の無い仕事と同じ種類のメッシュの拒否の文言は3言語で同じ(path: str) -> None:
    good = jobs.moving()
    twins = (JobMesh("body", "a"), JobMesh("body", "b"))
    assert job.problem(replace(good, bones=(), ticks=(Tick({}),))) == BONELESS
    assert job.problem(replace(good, meshes=twins, ticks=(Tick({}, check=True),))) == TWINS
    source = (manifest.SCHEMAS.parent / path).read_text(encoding="utf-8")
    assert [f'"{wording}"' in source for wording in (BONELESS, TWINS)] == [True] * 2


@pytest.mark.parametrize("free", [Tool.ANIM_DYNAMICS, Tool.KAWAII])
def test_鎖はanim_dynamicsとkawaiiではあってもなくても書けて参照のほかの道具では拒む(free: Tool) -> None:
    chain = (ChainJoint(1, JOINT),)
    line = f"joint 1 {job.doubles(*map(float, range(1, 15)))}"
    bare = replace(jobs.moving(), tool=free)
    assert line not in job.text(bare).splitlines()
    assert line in job.text(replace(bare, chain=chain)).splitlines()
    for tool in set(Tool) - {Tool.REFERENCE, Tool.ANIM_DYNAMICS, Tool.KAWAII}:
        assert job.problem(replace(bare, tool=tool, chain=())) is None
        assert job.problem(replace(bare, tool=tool, chain=chain)) == UNMATCHED


@pytest.mark.parametrize("path", READERS)
def test_道具と鎖の有無が合わない時の文言は3言語で同じ(path: str) -> None:
    assert job.problem(replace(jobs.moving(), tool=Tool.REFERENCE)) == UNMATCHED
    assert f'"{UNMATCHED}"' in (manifest.SCHEMAS.parent / path).read_text(encoding="utf-8")


def test_仕事の答えの軌跡は計測成立と読む_壊れた答えに受け口を合わせない(tmp_path: Path) -> None:
    store.write(tmp_path, jobs.recording())
    found = store.read(tmp_path)
    assert found.status is Status.ESTABLISHED
    assert found.manifest.frames == 4
    assert [row["reset"] for row in found.ticks] == [True, False, True, False]
    assert [row["teleport"] for row in found.ticks] == [False, True, False, False]


def test_受け口が埋める欄は仕事のファイルに書かない_先に決めた値を実測と取り違えない() -> None:
    planned = jobs.sections()
    for name, members in jobs.RECEIVED.items():
        assert set(members).isdisjoint(planned[name])
    assert planned["machine"] == {}
    assert planned["tool"]["enabled"] is False
