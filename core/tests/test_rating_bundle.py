import json
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import bundle, session
from yurecheck.rating.bundle import Material, Origin
from yurecheck.rating.tally import Verdict
from yurecheck.trace.manifest import Rejected

ROW: dict[str, Json] = {
    "video_id": "0a0a0a0a",
    "run_id": "run-1",
    "body": "alicia",
    "motion": "walk",
    "variant": "tuned",
    "metrics": {"dent": 1, "lift": None},
    "gold": None,
}
OTHER: dict[str, Json] = {**ROW, "video_id": "0b0b0b0b", "run_id": "run-2", "gold": "bad"}
COUPLE: dict[str, Json] = {"pair_id": "cccccccc", "videos": ["0a0a0a0a", "0b0b0b0b"]}
KEY: dict[str, Json] = {"schema": bundle.SCHEMA_ID, "seed": 3, "videos": [ROW, OTHER], "pairs": [COUPLE]}


def materials(home: Path) -> list[Material]:
    home.mkdir(exist_ok=True)
    found: list[Material] = []
    for index, variant in enumerate(("tuned", "stiff", "broken")):
        video = home / f"alicia-walk-{variant}.mp4"
        video.write_bytes(f"movie {index}".encode())
        origin = Origin(
            f"secretrun-{variant}",
            "alicia",
            "walk",
            variant,
            {"dent": index / 8, "lift": None},
            Verdict.BAD if variant == "broken" else None,
        )
        found.append(Material(origin, video))
    return found


PAIRS = [("secretrun-tuned", "secretrun-stiff")]


def test_組み立てた評価セットは評価ページの読み手でそのまま読め動画の中身が元と同じ(tmp_path: Path) -> None:
    given = materials(tmp_path / "source")
    key = bundle.build(given, PAIRS, 5, tmp_path / "set", tmp_path / "secret" / "deep" / "key.json")
    catalog = session.load(tmp_path / "set")
    files = session.files(tmp_path / "set", catalog)
    assert len(files) == 3
    origins = {item.video_id: item.origin for item in key.videos}
    for item in given:
        name = next(name for name, origin in origins.items() if origin == item.origin)
        assert files[name].name == f"{name}.mp4"
        assert files[name].read_bytes() == item.video.read_bytes()
        assert not files[name].samefile(item.video)
    assert catalog.couples == key.couples
    assert {origins[name].variant for name in key.couples[0].videos} == {"tuned", "stiff"}
    assert len(session.assemble(catalog, 0, 1)) == 5


def test_評価のディレクトリに秘密を書かず並びも出どころの順にしない(tmp_path: Path) -> None:
    key = bundle.build(materials(tmp_path / "source"), PAIRS, 5, tmp_path / "set", tmp_path / "key.json")
    text = (tmp_path / "set" / "catalog.json").read_text(encoding="utf-8")
    listed = [path.relative_to(tmp_path / "set").as_posix() for path in (tmp_path / "set").rglob("*")]
    for word in ("secretrun", "alicia", "walk", "tuned", "stiff", "broken", "dent", "gold", "bad", "seed"):
        assert word not in text
        assert not any(word in name for name in listed)
    ids = [item.video_id for item in key.videos]
    assert sorted(listed) == sorted(["catalog.json", "videos", *(f"videos/{name}.mp4" for name in ids)])
    assert ids == sorted(ids)
    raw = jsonvalue.table(jsonvalue.parse(text))
    assert raw is not None
    assert raw["videos"] == [{"video_id": name, "file": f"{name}.mp4", "run_id": name} for name in ids]


def test_対応表は書いたとおりに読み戻せて明らかな例の印と指標を持つ(tmp_path: Path) -> None:
    path = tmp_path / "key.json"
    key = bundle.build(materials(tmp_path / "source"), PAIRS, 5, tmp_path / "set", path)
    assert bundle.load_key(path) == key
    assert {item.origin.variant: item.origin.gold for item in key.videos} == {
        "tuned": None,
        "stiff": None,
        "broken": Verdict.BAD,
    }
    raw = jsonvalue.table(jsonvalue.parse(path.read_text(encoding="utf-8")))
    assert raw is not None
    [pair] = jsonvalue.tables(raw, "pairs")
    runs = {item.video_id: item.origin.run_id for item in key.videos}
    assert pair["run_ids"] == [runs[name] for name in key.couples[0].videos]


def test_IDは種と実行だけで決まり並びに依らず種が違えば全部変わる(tmp_path: Path) -> None:
    given = materials(tmp_path)
    first = bundle.hidden(given, PAIRS, 5)
    assert bundle.hidden(given[::-1], [(PAIRS[0][1], PAIRS[0][0])], 5) == first
    other = bundle.hidden(given, PAIRS, 6)
    names = [
        {*(item.video_id for item in key.videos), *(item.pair_id for item in key.couples)} for key in (first, other)
    ]
    assert [len(found) for found in names] == [4, 4]
    assert names[0].isdisjoint(names[1])
    assert all(session.BLIND_ID.fullmatch(name) for name in names[0] | names[1])
    assert bundle.blind_id(5, "video", ("run-1",)) == "e2090ff3d3a1cab0"


@pytest.mark.parametrize(
    "pair", [("secretrun-tuned", "secretrun-tuned"), ("secretrun-tuned", "x"), ("zz", "secretrun-tuned")]
)
def test_素材に無い動画や同じ動画の組は拒む(tmp_path: Path, pair: tuple[str, str]) -> None:
    with pytest.raises(Rejected, match=r"違う動画 2 本でない.*直し方: "):
        bundle.hidden(materials(tmp_path), [pair], 5)


def test_同じ実行や同じ組を2回渡したら拒む(tmp_path: Path) -> None:
    given = materials(tmp_path / "source")
    with pytest.raises(Rejected, match=r"同じ run_id が2回ある: secretrun-tuned"):
        bundle.hidden([*given, given[0]], [], 5)
    with pytest.raises(Rejected, match=r"同じ pair_id が2回ある"):
        bundle.build(given, [*PAIRS, *PAIRS], 5, tmp_path / "set", tmp_path / "key.json")
    assert not (tmp_path / "set").exists()


def test_対応表を評価のディレクトリの中に置かせず前の対応表も消さない(tmp_path: Path) -> None:
    given = materials(tmp_path / "source")
    with pytest.raises(Rejected, match=r"評価のディレクトリの中にある.*直し方: "):
        bundle.build(given, [], 5, tmp_path / "set", tmp_path / "set" / "videos" / ".." / "key.json")
    old = tmp_path / "key.json"
    old.write_text("old", encoding="utf-8")
    with pytest.raises(Rejected, match=r"対応表が既にある.*直し方: "):
        bundle.build(given, [], 5, tmp_path / "set", old)
    assert old.read_text(encoding="utf-8") == "old"
    assert not (tmp_path / "set").exists()


def test_空でないディレクトリや無い動画や有限でない指標なら何も書かない(tmp_path: Path) -> None:
    given = materials(tmp_path / "source")
    with pytest.raises(Rejected, match=r"評価のディレクトリが空でない.*直し方: "):
        bundle.build(given, [], 5, tmp_path / "source", tmp_path / "key.json")
    with pytest.raises(Rejected, match=r"評価のディレクトリが空でない.*直し方: "):
        bundle.build(given, [], 5, given[0].video, tmp_path / "key.json")
    for video in (tmp_path / "none.mp4", tmp_path / "source"):
        with pytest.raises(Rejected, match=r"素材の動画が無い.*直し方: "):
            bundle.build([replace(given[0], video=video)], [], 5, tmp_path / "set", tmp_path / "key.json")
    broken = replace(given[0], origin=replace(given[0].origin, metrics={"dent": float("nan")}))
    with pytest.raises(Rejected, match=r"指標 dent の値が有限の数でない.*直し方: "):
        bundle.build([broken], [], 5, tmp_path / "set", tmp_path / "key.json")
    with pytest.raises(Rejected, match=r"課題の目録に動画が無い.*直し方: "):
        bundle.build([], [], 5, tmp_path / "set", tmp_path / "key.json")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source"]
    (tmp_path / "set").mkdir()
    assert len(bundle.build(given, [], 5, tmp_path / "set", tmp_path / "key.json").videos) == 3


def test_対応表の数と印を型のある値に直す() -> None:
    found = bundle.secret_key(KEY)
    assert found.seed == 3
    assert [item.origin.gold for item in found.videos] == [None, Verdict.BAD]
    assert found.videos[0].origin == Origin("run-1", "alicia", "walk", "tuned", {"dent": 1.0, "lift": None})


@pytest.mark.parametrize(
    ("changes", "told"),
    [
        ({"schema": "x"}, "対応表の形式が違う"),
        ({"seed": "3"}, "seed が整数でない"),
        ({"videos": [ROW, ROW]}, "組 cccccccc が"),
        ({"videos": [ROW, OTHER, OTHER]}, "同じ video_id が2回ある: 0b0b0b0b"),
        ({"pairs": [COUPLE, COUPLE]}, "同じ pair_id が2回ある: cccccccc"),
        ({"videos": [{**ROW, "body": ""}, OTHER]}, "body が空である"),
        ({"videos": [{**ROW, "metrics": 3}, OTHER]}, "metrics が表でない"),
        ({"videos": [{**ROW, "metrics": {"dent": True}}, OTHER]}, "指標 dent の値が有限の数でない"),
        ({"videos": [{**ROW, "metrics": {"dent": "1"}}, OTHER]}, "指標 dent の値が有限の数でない"),
        ({"videos": [{**ROW, "gold": "undecided"}, OTHER]}, "gold に使えない値がある"),
        ({"videos": [{**ROW, "gold": 1}, OTHER]}, "gold に使えない値がある"),
        ({"videos": [{**ROW, "video_id": "alicia"}, OTHER]}, "video_id が乱数の ID でない"),
    ],
)
def test_形の合わない対応表は拒む(changes: dict[str, Json], told: str) -> None:
    with pytest.raises(Rejected, match=f"{told}.*直し方: "):
        bundle.secret_key({**KEY, **changes})


def test_対応表のファイルを読めなければ拒む(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match=r"対応表を読めない.*直し方: "):
        bundle.load_key(tmp_path / "none.json")
    with pytest.raises(Rejected, match=r"対応表の形式が違う.*直し方: "):
        bundle.secret_key(json.dumps(KEY))
