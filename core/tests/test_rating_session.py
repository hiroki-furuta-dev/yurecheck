import itertools
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import session
from yurecheck.rating.record import Kind
from yurecheck.rating.session import Catalog, Couple, Task, Video
from yurecheck.trace.manifest import Rejected

ONE: dict[str, Json] = {"video_id": "0a0a0a0a", "file": "one.mp4", "run_id": "run-1", "engine": "unity"}
TWO: dict[str, Json] = {"video_id": "0b0b0b0b", "file": "two.mp4", "run_id": "run-2"}
COUPLE: dict[str, Json] = {"pair_id": "cccccccc", "videos": ["0a0a0a0a", "0b0b0b0b"]}
LISTED: dict[str, Json] = {"schema": "yurecheck.rating-catalog/1.0.0", "videos": [ONE, TWO], "pairs": [COUPLE]}


def many(count: int) -> Catalog:
    videos = tuple(Video(f"{index:08x}", f"{index}.mp4", f"run-{index}") for index in range(count))
    couples = tuple(
        Couple(f"{index:08x}", (videos[index].video_id, videos[index + 1].video_id)) for index in range(count - 1)
    )
    return Catalog(videos, couples)


def names(tasks: tuple[Task, ...], kind: Kind, repeat: bool = False) -> list[str]:
    return [task.key.item_id for task in tasks if task.key.kind is kind and task.key.repeat is repeat]


def test_目録から動画と組を読み知らない項目は対応表として通す() -> None:
    assert session.catalog(LISTED) == Catalog(
        (Video("0a0a0a0a", "one.mp4", "run-1"), Video("0b0b0b0b", "two.mp4", "run-2")),
        (Couple("cccccccc", ("0a0a0a0a", "0b0b0b0b")),),
    )


@pytest.mark.parametrize(
    ("changes", "told"),
    [
        ({"schema": "x"}, "目録の形式が違う"),
        ({"videos": []}, "違う動画 2 本でない"),
        ({"videos": [], "pairs": []}, "目録に動画が無い"),
        ({"videos": [ONE, 3]}, "目録の形が違う"),
        ({"videos": [{**ONE, "video_id": "unity-before"}]}, "video_id が乱数の ID でない"),
        ({"videos": [ONE, TWO, ONE]}, "同じ video_id が2回ある: 0a0a0a0a"),
        ({"videos": [{**ONE, "file": "../one.mp4"}, TWO]}, "ファイル名に使えない"),
        ({"videos": [{**ONE, "file": "a\\one.mp4"}, TWO]}, "ファイル名に使えない"),
        ({"videos": [{**ONE, "file": "one\0.mp4"}, TWO]}, "ファイル名に使えない"),
        ({"videos": [{**ONE, "file": "catalog.json"}, TWO]}, "ファイル名に使えない"),
        ({"videos": [{"video_id": "0a0a0a0a", "file": "one.mp4"}, TWO]}, "run_id が文字列でない"),
        ({"pairs": [COUPLE, COUPLE]}, "同じ pair_id が2回ある: cccccccc"),
        ({"pairs": [{**COUPLE, "pair_id": "before-after"}]}, "pair_id が乱数の ID でない"),
        ({"pairs": [{**COUPLE, "videos": ["0a0a0a0a", "0a0a0a0a"]}]}, "違う動画 2 本でない"),
        ({"pairs": [{**COUPLE, "videos": ["0a0a0a0a", "0d0d0d0d"]}]}, "違う動画 2 本でない"),
        ({"pairs": [{**COUPLE, "videos": ["0a0a0a0a"]}]}, "違う動画 2 本でない"),
    ],
)
def test_盲検を破る名前と合わない目録は拒む(changes: dict[str, Json], told: str) -> None:
    with pytest.raises(Rejected, match=f"{told}.*直し方: "):
        session.catalog({**LISTED, **changes})


def test_出題列は単体と再提示と2本比較の順に全部を1回ずつ出す() -> None:
    found = many(10)
    tasks = session.assemble(found, 3, 4)
    assert [(task.key.kind, task.key.repeat) for task in tasks] == [
        *[(Kind.SINGLE, False)] * 10,
        *[(Kind.SINGLE, True)] * 4,
        *[(Kind.PAIR, False)] * 9,
    ]
    first = names(tasks, Kind.SINGLE)
    assert sorted(first) == [video.video_id for video in found.videos]
    assert first != sorted(first)
    assert sorted(names(tasks, Kind.SINGLE, True)) == sorted(first[:4])
    assert sorted(names(tasks, Kind.PAIR)) == [couple.pair_id for couple in found.couples]
    assert all(task.videos == (task.key.item_id,) for task in tasks if task.key.kind is Kind.SINGLE)


def test_同じ種なら目録の並びに依らず同じ列になり種が違えば変わる() -> None:
    found = many(8)
    turned = Catalog(
        found.videos[::-1], tuple(Couple(c.pair_id, (c.videos[1], c.videos[0])) for c in found.couples[::-1])
    )
    assert session.assemble(found, "0/s01/r01", 2) == session.assemble(turned, "0/s01/r01", 2)
    assert session.assemble(found, "0/s01/r01", 2) != session.assemble(found, "0/s01/r02", 2)


def test_左右は種で入れ替わる() -> None:
    found = session.catalog(LISTED)
    sides = [session.assemble(found, seed, 0)[-1].videos for seed in range(40)]
    assert set(sides) == {("0a0a0a0a", "0b0b0b0b"), ("0b0b0b0b", "0a0a0a0a")}
    assert 10 <= sides.count(("0a0a0a0a", "0b0b0b0b")) <= 30


def test_同じ動画を続けて出さない() -> None:
    for seed in range(40):
        order = [task.key.item_id for task in session.assemble(many(3), seed, 3)][:6]
        assert all(before != after for before, after in itertools.pairwise(order))
        assert sorted(order[3:]) == sorted(order[:3])
    assert len(session.assemble(many(1), 0, 1)) == 2


def test_再提示の数は既定で2割の切り上げにし動画の数を超えたら拒む() -> None:
    assert [session.usual_repeats(many(count)) for count in (1, 5, 6)] == [1, 1, 2]
    for repeats in (-1, 4):
        with pytest.raises(Rejected, match=r"再提示の数が範囲の外にある.*直し方: "):
            session.assemble(many(3), 0, repeats)


def test_目録のファイルと動画の置き場を読む(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match=r"目録を読めない.*直し方: "):
        session.load(tmp_path)
    (tmp_path / "catalog.json").write_text(jsonvalue.canonical(LISTED), encoding="utf-8")
    found = session.load(tmp_path)
    videos = tmp_path / "videos"
    videos.mkdir()
    (videos / "one.mp4").write_bytes(b"1")
    with pytest.raises(Rejected, match=r"動画が videos/ に無い: two.mp4"):
        session.files(tmp_path, found)
    (videos / "two.mp4").write_bytes(b"2")
    assert session.files(tmp_path, found) == {
        "0a0a0a0a": (videos / "one.mp4").resolve(),
        "0b0b0b0b": (videos / "two.mp4").resolve(),
    }


def test_置き場の外を指すリンクの動画は拒む(tmp_path: Path) -> None:
    videos = tmp_path / "videos"
    videos.mkdir()
    (videos / "one.mp4").write_bytes(b"1")
    (tmp_path / "secret").write_bytes(b"s")
    (videos / "two.mp4").symlink_to(tmp_path / "secret")
    with pytest.raises(Rejected, match=r"動画が videos/ に無い: two.mp4"):
        session.files(tmp_path, session.catalog(LISTED))


def test_種から決まる列は版が変わっても同じ() -> None:
    tasks = session.assemble(many(5), "0/s01/r01", 3)
    assert " ".join("-".join(name[-1] for name in task.videos) for task in tasks) == "4 0 3 2 1 3 0 4 2-3 4-3 1-2 0-1"
