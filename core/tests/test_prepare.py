import http.client
import sys
import threading
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.assets import avatar, clips
from yurecheck.assets.clips import Clip
from yurecheck.engine import filming, prepare, preview
from yurecheck.engine.prepare import Body, Pairing, Plan
from yurecheck.engine.preview import Scores
from yurecheck.ext import jsonvalue
from yurecheck.judge import thresholds
from yurecheck.metrics.lifting import Lift
from yurecheck.metrics.penetration import Dent
from yurecheck.metrics.swaying import Sway
from yurecheck.rating import bundle, serve, session
from yurecheck.render import movie
from yurecheck.render.drawing import Image
from yurecheck.synthetic import dress
from yurecheck.trace.manifest import Rejected

LINES = thresholds.load()
KEEPER = (
    "import pathlib, sys; pathlib.Path(sys.argv[-1]).write_bytes(b'\\x00\\x00\\x00\\x18ftyp' + sys.stdin.buffer.read())"
)


@pytest.fixture
def model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    whole = clips.clip
    wrote = movie.write

    def brief(found: avatar.Avatar, name: str) -> Clip:
        return whole(found, name, 20, 3.0)

    def kept(images: Iterable[Image], rate: str, path: Path) -> None:
        wrote(images, rate, path, (sys.executable, "-c", KEEPER))

    monkeypatch.setattr(clips, "clip", brief)
    monkeypatch.setattr(movie, "write", kept)
    monkeypatch.setattr(filming, "WIDTH", 16)
    monkeypatch.setattr(filming, "HEIGHT", 36)
    path = tmp_path / "dress.vrm"
    path.write_bytes(dress.glb(0.25, 0.5, 0.4))
    return path


def plan(path: Path) -> Plan:
    bodies = (Body("one", "dress", path), Body("two", "dress", path))
    return Plan(bodies, ("spin",), ("default", "loose"), Pairing.BASE, 20, 10)


def asked(port: int, path: str) -> bytes:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", path)
        answer = connection.getresponse()
        assert answer.status == 200
        return answer.read()
    finally:
        connection.close()


def test_一括で作った評価セットは_対応表も目録も読め_評価ページがそのまま出題して動画を返す(
    model: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    directory, key_path = tmp_path / "set", tmp_path / "secret" / "key.json"
    given = [str(directory), "--key", str(key_path), "--seed", "7", "--every", "20", "--idle-every", "10"]
    given += ["--body", "one", "dress", str(model), "--body", "two", "dress", str(model)]
    given += ["--motion", "spin", "--variant", "default", "loose", "--pairs", "default"]
    assert prepare.main(given) == 0
    shown = capfd.readouterr()
    assert "動画 4 本、比べる組 2 個" in shown.out
    assert f"python -m yurecheck.rating.serve {directory} --rater r01 --group creator" in shown.out
    assert "4/4 two/spin/loose" in shown.err

    key = bundle.load_key(key_path)
    assert key.seed == 7
    runs = {item.video_id: item.origin.run_id for item in key.videos}
    assert set(runs.values()) == {
        f"{body}/spin/{variant}" for body in ("one", "two") for variant in ("default", "loose")
    }
    assert {(item.origin.body, item.origin.motion) for item in key.videos} == {("dress", "spin")}
    assert {frozenset(runs[name] for name in item.videos) for item in key.couples} == {
        frozenset({f"{body}/spin/default", f"{body}/spin/loose"}) for body in ("one", "two")
    }
    values = {item.origin.variant: item.origin.metrics for item in key.videos}
    assert all(value is not None for metrics in values.values() for value in metrics.values())
    assert values["loose"]["sway_offset_m"] != values["default"]["sway_offset_m"]

    catalog = session.load(directory)
    files = session.files(directory, catalog)
    assert set(files) == set(runs)
    shared = "".join(path.name for path in directory.rglob("*")) + (directory / "catalog.json").read_text("utf-8")
    assert not any(word in shared for word in ("dress", "spin", "loose", "default", "one", "two"))

    sitting = serve.sit(directory, "r01", "creator", tmp_path / "ratings.jsonl")
    server = serve.server(sitting, 0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        assert any(name in asked(server.server_port, "/api/next").decode("utf-8") for name in files)
        for name, path in files.items():
            film = asked(server.server_port, f"/videos/{name}.mp4")
            assert film == path.read_bytes()
            assert film[4:8] == b"ftyp"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_対応表の指標は_1本ずつのプレビューの値と同じ(model: Path, tmp_path: Path) -> None:
    given = replace(plan(model), bodies=(Body("one", "dress", model),), variants=("default",), pairing=Pairing.NONE)
    (secret,) = prepare.prepare(given, 0, tmp_path / "set", tmp_path / "key.json").videos
    found = avatar.load(model.read_bytes())
    shot = preview.take(found, clips.clip(found, "spin"))
    scores, sway = preview.measure(shot, 20, 10, LINES), preview.sway(shot, LINES)
    assert scores.lift is not None
    assert secret.origin.metrics == prepare.metrics(shot, scores, sway)
    assert secret.origin.metrics["dent_deepest_m"] == scores.dent.deepest_m
    assert secret.origin.metrics["lift_high_m"] == scores.lift.high_m


def test_指標は長さと鎖の長さで割った比を並べ_測れない値は空にする(model: Path) -> None:
    found = avatar.load(model.read_bytes())
    shot = replace(preview.take(found, clips.clip(found, "spin")), length_m=0.5)
    whole = prepare.metrics(shot, Scores(Dent(0.01, 3, 0.25), Lift(0.02, 0.04), 1, 1), Sway(0.03, 0.04, 0.005, 0.5))
    assert whole == {
        "dent_deepest_m": 0.01,
        "dent_deepest_ratio": 0.02,
        "dent_share": 0.25,
        "lift_high_m": 0.02,
        "lift_high_ratio": 0.04,
        "sway_offset_m": 0.03,
        "sway_offset_ratio": 0.06,
        "sway_swing_m": 0.04,
        "sway_swing_ratio": 0.08,
        "sway_flutter_m": 0.005,
        "sway_flutter_ratio": 0.01,
    }
    short = prepare.metrics(shot, Scores(Dent(0.01, 3, 0.25), None, 1, 1), Sway(0.03, 0.04, None, 0.5))
    missing = {name for name, value in short.items() if value is None}
    assert missing == {"lift_high_m", "lift_high_ratio", "sway_flutter_m", "sway_flutter_ratio"}


def test_比べる組は同じ体と動きの中だけで作る_方針が無ければ作らない(model: Path) -> None:
    given = replace(plan(model), motions=("spin", "hop"), variants=("stiff", "default", "loose"))
    assert prepare.pairs(given) == [
        (f"{body}/{motion}/default", f"{body}/{motion}/{variant}")
        for body in ("one", "two")
        for motion in ("spin", "hop")
        for variant in ("stiff", "loose")
    ]
    assert prepare.pairs(replace(given, pairing=Pairing.NONE)) == []


def test_使えない指定は_動画を作る前に拒む(model: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        pytest.fail("動画を作り始めた")

    monkeypatch.setattr(preview, "take", refuse)
    whole = plan(model)
    (tmp_path / "old.json").write_text("{}", encoding="utf-8")
    for given, key, why in (
        (replace(whole, bodies=()), "key.json", "体が無いか"),
        (replace(whole, bodies=(Body("a/b", "x", model),)), "key.json", "名前に / がある"),
        (replace(whole, bodies=(Body("a", "", model),)), "key.json", "系統が空か"),
        (replace(whole, bodies=(whole.bodies[0], whole.bodies[0])), "key.json", "同じ 体の名前 が2回ある: one"),
        (replace(whole, motions=("jump",)), "key.json", "動きに、無い名前があるか、1つも無い: jump"),
        (replace(whole, motions=("spin", "spin")), "key.json", "同じ 動き が2回ある: spin"),
        (replace(whole, variants=()), "key.json", "変種に、無い名前があるか、1つも無い"),
        (replace(whole, variants=("loose", "stiff")), "key.json", "比べる組を作れない"),
        (replace(whole, variants=("default",)), "key.json", "比べる組を作れない"),
        (replace(whole, every=0), "key.json", "正でない数がある"),
        (replace(whole, idle_every=0), "key.json", "正でない数がある"),
        (whole, "set/key.json", "対応表の置き場が評価のディレクトリの中にある"),
        (whole, "old.json", "対応表が既にある"),
        (replace(whole, bodies=(whole.bodies[0], Body("b", "x", tmp_path / "無い"))), "key.json", "VRM のファイルを"),
    ):
        with pytest.raises(Rejected, match=f"{why}.*直し方: "):
            prepare.prepare(given, 0, tmp_path / "set", tmp_path / key)
        assert not (tmp_path / "set").exists()


def test_途中で測れない組があれば_どの組かと直し方を出して終わり_評価セットを残さない(
    model: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    def broken(*_: object) -> None:
        raise Rejected("測れない。直し方: 直す")

    monkeypatch.setattr(preview, "measure", broken)
    directory, key = tmp_path / "set", tmp_path / "key.json"
    given = [str(directory), "--key", str(key), "--body", "one", "dress", str(model), "--motion", "hop"]
    assert prepare.main(given) == 1
    assert "one/hop/default を作れない: 測れない。直し方: 直す" in capfd.readouterr().err
    assert not directory.exists()
    assert not key.exists()


def test_動きと変種は省くと全部_組は省くと作らない() -> None:
    given = prepare.options(["set", "--key", "k.json", "--body", "a", "x", "a.vrm"])
    assert (given.motion, given.variant) == (list(clips.MOTIONS), ["default", "stiff", "loose", "no_colliders"])
    assert (given.pairs, given.seed, given.every, given.idle_every) == (Pairing.NONE, 0, 10, 30)
    assert jsonvalue.canonical(given.body) == '[["a","x","a.vrm"]]\n'
