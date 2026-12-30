from dataclasses import replace
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.intake import remote
from yurecheck.intake.remote import RemoteRecord
from yurecheck.synthetic import scene
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Status

BUILT = "ab" * 20
OTHER = "cd" * 20
RECORD: dict[str, Json] = {
    "name": "engine",
    "ok": True,
    "count": 13,
    "inputs": {"engines/": "0" * 64},
    "commit": BUILT,
    "ran_at": "2026-01-01T00:00:00+00:00",
    "machine": "Windows-11",
}


def taken(directory: Path, frames: int, commit: str) -> Trace:
    recording = scene.recording("unity", frames, 60)
    receiver = {**jsonvalue.member(recording.header, "receiver"), "commit": commit}
    store.write(directory, replace(recording, header={**recording.header, "receiver": receiver}))
    return store.read(directory)


def record(**changed: Json) -> RemoteRecord:
    return remote.load(jsonvalue.canonical({**RECORD, **changed}))


def test_受け口のコミットと結果のコミットが合わなければ取り込まない_手元の申告でなく記録で残す(tmp_path: Path) -> None:
    same = taken(tmp_path / "same", 4, BUILT)
    assert same.manifest.receiver_commit == BUILT
    assert remote.accept(record(), [same]) == (same,)
    stale = taken(tmp_path / "stale", 5, OTHER)
    message = (
        f"受け口のコミットと結果のコミットが合わない: 実行 {stale.manifest.run_id[:12]} の受け口は cdcdcdcdcdcd、"
        "結果の記録は abababababab。取り込まない。"
        "直し方: 結果を記録した commit の受け口で軌跡を取り直すか、受け口の commit で検査を実行し直す"
    )
    with pytest.raises(Rejected) as refused:
        remote.accept(record(), [same, stale])
    assert str(refused.value) == message
    with pytest.raises(Rejected, match="受け口のコミットと結果のコミットが合わない"):
        remote.accept(record(commit=OTHER), [stale, same])
    assert remote.accept(record(commit=OTHER), [stale]) == (stale,)


@pytest.mark.parametrize(("changed", "count"), [({"ok": False}, 13), ({"count": 0}, 0), ({"ok": False, "count": 0}, 0)])
def test_別の機械の検査が落ちた結果は取り込まない_合格0件も落ちたと数える(
    tmp_path: Path, changed: dict[str, Json], count: int
) -> None:
    trace = taken(tmp_path, 4, BUILT)
    with pytest.raises(Rejected) as refused:
        remote.accept(record(**changed), [trace])
    assert str(refused.value) == (
        f"別の機械の検査 engine が落ちている(合格 {count} 件)。取り込まない。"
        "直し方: 別の機械での検査を通してから、結果を記録し直す"
    )


def test_軌跡の無い結果は取り込まない_空の取り込みを成功と数えない() -> None:
    with pytest.raises(Rejected) as refused:
        remote.accept(record(), [])
    assert str(refused.value) == (
        "別の機械の検査 engine の結果に、取り込む軌跡が無い。直し方: 軌跡のフォルダを結果と一緒に渡す"
    )


def test_計測の成立しない軌跡が1つでもあれば取り込まない_どの実行がなぜかを出し_成立した軌跡だけなら通す(
    tmp_path: Path,
) -> None:
    sound, broken = taken(tmp_path / "sound", 4, BUILT), taken(tmp_path / "broken", 5, BUILT)
    assert remote.accept(record(), [sound, broken]) == (sound, broken)
    (tmp_path / "broken" / "bones" / "pos.npy").unlink()
    (tmp_path / "broken" / "events.jsonl").write_text("{}", encoding="utf-8")
    lacking = store.read(tmp_path / "broken")
    assert lacking.status is Status.NOT_ESTABLISHED
    with pytest.raises(Rejected) as refused:
        remote.accept(record(), [sound, lacking])
    assert str(refused.value) == (
        f"計測の成立しない軌跡がある: 実行 {lacking.manifest.run_id[:12]} の状態は "
        "計測不成立(array-missing, file-sha256)。取り込まない。"
        "直し方: 指摘を解消して軌跡を取り直すか、軌跡のフォルダを欠けも書き換えも無い形で渡し直す"
    )
    assert remote.accept(record(), [sound]) == (sound,)


def test_結果の記録は型のある値として読む() -> None:
    assert record() == RemoteRecord("engine", True, 13, BUILT, "Windows-11")
    assert record(ok=False, count=2, name="other", machine="m") == RemoteRecord("other", False, 2, BUILT, "m")


@pytest.mark.parametrize(
    "broken",
    [
        {**RECORD, "commit": "abc"},
        {**RECORD, "count": -1},
        {**RECORD, "ok": "yes"},
        {**RECORD, "inputs": {"engines/": "short"}},
        {**RECORD, "verdict": "合格"},
        {key: value for key, value in RECORD.items() if key != "commit"},
    ],
)
def test_形の違う結果の記録は読まない_手で書いた記録を取り込みに使わない(broken: dict[str, Json]) -> None:
    with pytest.raises(
        Rejected,
        match=r"別の機械の結果の記録がスキーマに合わない: .+。直し方: 記録は手で書かず、別の機械で uv run mad remote run を実行して作る",
    ):
        remote.load(jsonvalue.canonical(broken))


def test_壊れたJSONと表でない結果の記録は読まない() -> None:
    with pytest.raises(Rejected, match="別の機械の結果の記録を読めない: "):
        remote.load("{")
    with pytest.raises(Rejected, match="別の機械の結果の記録がスキーマに合わない: "):
        remote.load("[]")
