from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import scene
from yurecheck.trace import npy, store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.verdict import Finding, Status

Table = dict[str, Json]


def written(directory: Path, frames: int = 4) -> Path:
    store.write(directory, scene.recording("unity", frames, 60))
    return directory


def table(found: Json) -> Table:
    return dict(jsonvalue.table(found) or {})


def edit_manifest(directory: Path, change: Callable[[Table], None]) -> None:
    path = directory / "manifest.json"
    found = table(jsonvalue.parse(path.read_text(encoding="utf-8")))
    change(found)
    path.write_text(jsonvalue.canonical(found), encoding="utf-8")


def edit_array(directory: Path, name: str, change: Callable[[Table], None]) -> None:
    def apply(found: Table) -> None:
        listed = table(found["arrays"])
        spec = table(listed[name])
        change(spec)
        found["arrays"] = {**listed, name: spec}

    edit_manifest(directory, apply)


def set_chunks(spec: Table, *chunks: tuple[str, int, int, bytes]) -> None:
    spec["chunks"] = [
        {"path": path, "first_row": first, "rows": rows, "sha256": store.digest(data)}
        for path, first, rows, data in chunks
    ]


def codes(directory: Path) -> list[str]:
    return [finding.code for finding in store.read(directory).findings]


def test_書いた軌跡は計測成立で読める_書き手と読み手が同じ形式を使う(tmp_path: Path) -> None:
    trace = store.read(written(tmp_path))
    assert trace.status is Status.ESTABLISHED
    assert trace.findings == ()
    assert trace.manifest.frames == 4
    assert sorted(trace.arrays) == ["bones/final", "bones/pos", "bones/primary", "bones/rot", "dt", "frame_tags"]
    source = scene.recording("unity", 4, 60).arrays
    for name, values in trace.arrays.items():
        assert values.tobytes() == source[name].tobytes()
        assert arrays.shape(values) == arrays.shape(source[name])
    assert trace.manifest.arrays["bones/pos"].dtype == "<f4"
    assert trace.manifest.arrays["bones/pos"].shape == (4, 4, 3)
    assert trace.manifest.arrays["bones/pos"].chunks[0].path == "bones/pos.npy"
    assert trace.manifest.arrays["bones/pos"].chunks[0].rows == 4
    assert trace.manifest.arrays["bones/pos"].chunks[0].first_row == 0
    tick_text = (tmp_path / "tick.jsonl").read_text(encoding="utf-8")
    assert tick_text == "".join(jsonvalue.canonical(row) for row in scene.recording("unity", 4, 60).ticks)
    assert list(trace.ticks) == list(scene.recording("unity", 4, 60).ticks)
    assert (tmp_path / "events.jsonl").read_bytes() == b""
    summary_text = (tmp_path / "engine_summary.json").read_text(encoding="utf-8")
    assert summary_text == jsonvalue.canonical(scene.recording("unity", 4, 60).summary)
    assert trace.manifest.files["tick.jsonl"].size == len(tick_text.encode("utf-8"))
    assert trace.manifest.files["engine_summary.json"].size == len(summary_text.encode("utf-8"))
    assert trace.directory == tmp_path


def test_目録の形とSHA256が配列と違えば計測不成立_書き換わった記録を数値として扱わない(tmp_path: Path) -> None:
    directory = written(tmp_path)
    path = directory / "bones/final.npy"
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 0x01
    path.write_bytes(bytes(raw))
    trace = store.read(directory)
    assert trace.status is Status.NOT_ESTABLISHED
    assert trace.findings == (Finding("array-sha256", "bones/final[0]", "bones/final.npy の SHA-256 が目録と違う"),)
    assert "bones/final" not in trace.arrays
    assert "bones/primary" in trace.arrays


def test_配列の形が目録と違えば計測不成立_hashが合っていても形を確かめる(tmp_path: Path) -> None:
    directory = written(tmp_path)
    short = npy.encode(arrays.block(np.zeros((3, 4, 3)), "<f4"))
    (directory / "bones/pos.npy").write_bytes(short)
    edit_array(directory, "bones/pos", lambda spec: set_chunks(spec, ("bones/pos.npy", 0, 4, short)))
    assert store.read(directory).findings == (
        Finding("array-shape", "bones/pos[0]", "bones/pos.npy の形が (3, 4, 3) で、目録の (4, 4, 3) と違う"),
    )
    wide = npy.encode(arrays.block(np.zeros((4, 4, 4)), "<f4"))
    (directory / "bones/pos.npy").write_bytes(wide)
    edit_array(directory, "bones/pos", lambda spec: set_chunks(spec, ("bones/pos.npy", 0, 4, wide)))
    assert codes(directory) == ["array-shape"]


def test_配列の型が目録と違えば計測不成立_精度の違う値を黙って読み替えない(tmp_path: Path) -> None:
    directory = written(tmp_path)
    single = npy.encode(arrays.block(np.full(4, 1.0 / 60.0), "<f4"))
    (directory / "dt.npy").write_bytes(single)
    edit_array(directory, "dt", lambda spec: set_chunks(spec, ("dt.npy", 0, 4, single)))
    assert store.read(directory).findings == (
        Finding("array-dtype", "dt[0]", "dt.npy の型が <f4 で、目録の <f8 と違う"),
    )


def test_配列のファイルが無いか壊れていれば計測不成立(tmp_path: Path) -> None:
    directory = written(tmp_path)
    (directory / "frame_tags.npy").unlink()
    assert store.read(directory).findings == (
        Finding("array-missing", "frame_tags[0]", "ファイルを読めない: frame_tags.npy"),
    )
    garbage = b"not an array"
    (directory / "frame_tags.npy").write_bytes(garbage)
    edit_array(directory, "frame_tags", lambda spec: set_chunks(spec, ("frame_tags.npy", 0, 4, garbage)))
    found = store.read(directory).findings
    assert [(finding.code, finding.where) for finding in found] == [("array-malformed", "frame_tags[0]")]
    assert found[0].detail.startswith("frame_tags.npy: NPY の版 1.0 の先頭の印が無い")


def test_チャンクに分けた配列は行の順につないで読む_長い軌跡を分けて書ける(tmp_path: Path) -> None:
    directory = written(tmp_path)
    values = np.array([0.1, 0.2, 0.3, 0.4])
    first = npy.encode(arrays.block(values[:1], "<f8"))
    second = npy.encode(arrays.block(values[1:], "<f8"))
    (directory / "dt").mkdir()
    (directory / "dt/000000.npy").write_bytes(first)
    (directory / "dt/000001.npy").write_bytes(second)
    edit_array(
        directory, "dt", lambda spec: set_chunks(spec, ("dt/000000.npy", 0, 1, first), ("dt/000001.npy", 1, 3, second))
    )
    trace = store.read(directory)
    assert trace.findings == ()
    assert trace.arrays["dt"].tobytes() == values.tobytes()


def test_チャンクの行が続かないか合計が合わなければ計測不成立_抜けと重なりを見つける(tmp_path: Path) -> None:
    directory = written(tmp_path)
    values = np.array([0.1, 0.2, 0.3, 0.4])
    first = npy.encode(arrays.block(values[:1], "<f8"))
    second = npy.encode(arrays.block(values[1:], "<f8"))
    (directory / "a.npy").write_bytes(first)
    (directory / "b.npy").write_bytes(second)
    edit_array(directory, "dt", lambda spec: set_chunks(spec, ("a.npy", 0, 1, first), ("b.npy", 2, 3, second)))
    assert store.read(directory).findings == (
        Finding("array-chunks", "dt[1]", "先頭の行が 2 で、前のチャンクの終わり 1 と続かない"),
    )
    edit_array(directory, "dt", lambda spec: set_chunks(spec, ("b.npy", 0, 3, second)))
    assert store.read(directory).findings == (
        Finding("array-chunks", "dt", "チャンクの行の合計が 3 で、目録の形 (4,) と違う"),
    )
    edit_array(directory, "dt", lambda spec: set_chunks(spec, ("b.npy", 1, 3, second)))
    assert store.read(directory).findings == (
        Finding("array-chunks", "dt[0]", "先頭の行が 1 で、前のチャンクの終わり 0 と続かない"),
    )


def test_決まりと違う型や形を書いた目録は計測不成立_フレーム数と骨の数をそろえる(tmp_path: Path) -> None:
    directory = written(tmp_path)

    def more_frames(found: Table) -> None:
        found["tick"] = {**table(found["tick"]), "frames": 5}

    edit_manifest(directory, more_frames)
    found = store.read(directory).findings
    assert [finding.code for finding in found] == [*["array-layout"] * 6, "tick-count"]
    assert found[0] == Finding("array-layout", "bones/final", "先頭の次元が 4 で、目録のフレーム数 5 と違う")
    assert store.read(directory).arrays["dt"].tobytes() == np.full(4, 1.0 / 60.0).tobytes()


def test_骨の数が配列ごとに違えば計測不成立_別の骨の値を同じ番号で読まない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    fewer = {**recording.arrays, "bones/rot": recording.arrays["bones/rot"][:, :3]}
    store.write(tmp_path, replace(recording, arrays=fewer))
    assert store.read(tmp_path).findings == (
        Finding(
            "array-layout",
            "bones",
            "骨の数が配列ごとに違う: bones/primary=4, bones/final=4, bones/pos=4, bones/rot=3",
        ),
    )


def test_刻みの台帳と要約のファイルが目録と違えば計測不成立_後から書き換えた記録を使わない(tmp_path: Path) -> None:
    directory = written(tmp_path)
    path = directory / "tick.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace('"lod":0', '"lod":1'), encoding="utf-8")
    assert store.read(directory).findings == (
        Finding("file-sha256", "tick.jsonl", "tick.jsonl の SHA-256 か大きさが目録と違う"),
    )
    written(directory)
    (directory / "events.jsonl").unlink()
    assert store.read(directory).findings == (
        Finding("file-missing", "events.jsonl", "ファイルを読めない: events.jsonl"),
    )
    written(directory)
    (directory / "tick.jsonl").unlink()
    missing = store.read(directory)
    assert missing.findings == (Finding("file-missing", "tick.jsonl", "ファイルを読めない: tick.jsonl"),)
    assert missing.ticks == ()
    written(directory)

    def wrong_size(found: Table) -> None:
        files = table(found["files"])
        found["files"] = {**files, "engine_summary.json": {**table(files["engine_summary.json"]), "bytes": 99}}

    edit_manifest(directory, wrong_size)
    assert codes(directory) == ["file-sha256"]


def test_目録の無いフォルダは読まない(tmp_path: Path) -> None:
    with pytest.raises(
        Rejected, match=r"目録を読めない: .*manifest\.json。直し方: 実行のフォルダに manifest\.json があるか"
    ):
        store.read(tmp_path)
    (tmp_path / "manifest.json").write_bytes(b"\xff\xfe")
    with pytest.raises(Rejected, match="目録を読めない"):
        store.read(tmp_path)


def test_決まりに無い配列やスキーマに合わない目録は書かない_壊れた軌跡を残さない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    with pytest.raises(Rejected, match="決まった名前の配列でない: bones/world"):
        store.write(tmp_path, replace(recording, arrays={**recording.arrays, "bones/world": recording.arrays["dt"]}))
    with pytest.raises(Rejected, match="'verdict' was unexpected"):
        store.write(tmp_path, replace(recording, header={**recording.header, "verdict": "pass"}))
    assert list(tmp_path.iterdir()) == []


def test_SHA256と行の書き出しは決まった形になる() -> None:
    assert store.digest(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert store.lines([{"b": 1, "a": "あ"}, {}]) == '{"a":"あ","b":1}\n{}\n'.encode()
    assert store.lines([]) == b""
