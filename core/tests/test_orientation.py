from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from yurecheck.assets import skeleton
from yurecheck.ext import arrays
from yurecheck.judge import thresholds
from yurecheck.synthetic import chain, header, scene
from yurecheck.synthetic.header import Engine
from yurecheck.trace import inspect, orientation, store, summary
from yurecheck.trace.store import Recording, Trace
from yurecheck.trace.verdict import Finding, Status


def examined(directory: Path, recording: Recording) -> Trace:
    store.write(directory, recording)
    return inspect.examine(store.read(directory), thresholds.load(), chain.SKELETON)


def applied_again(recording: Recording, engine: Engine) -> Recording:
    matrix = np.array(header.ENGINE_TO_CANONICAL[engine])
    moved = recording.arrays["bones/pos"].astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
    loaded = {**recording.arrays, "bones/pos": moved.astype(np.float32)}
    return replace(recording, arrays=loaded, summary=summary.count(loaded, recording.ticks))


@pytest.mark.parametrize(("engine", "ratio"), [("unity", -1.0), ("unreal", -1e-6)])
def test_変換の行列を二重に掛けると検証が落ちる_向きと単位のずれた軌跡で距離を測らない(
    tmp_path: Path, engine: Engine, ratio: float
) -> None:
    recording = scene.recording(engine, 4, 60)
    assert examined(tmp_path / "once", recording).status is Status.ESTABLISHED
    twice = examined(tmp_path / "twice", applied_again(recording, engine))
    assert twice.status is Status.NOT_ESTABLISHED
    assert [finding.code for finding in twice.findings] == ["coordinates-probe"]
    assert twice.findings[0].where == "bones/pos"
    assert twice.findings[0].detail.startswith(
        "4 フレームで、検算の四面体の体積が rest の 1 倍から 0.001 より離れている(最初はフレーム 0 で "
    )
    found = orientation.ratios(
        applied_again(recording, engine).arrays["bones/pos"], chain.SKELETON.probe, skeleton.rest_volume(chain.SKELETON)
    )
    assert found == pytest.approx([ratio] * 4, rel=1e-3)


def test_検算の体積の比は動いても1のまま_剛体の動きでは変わらない量で確かめる() -> None:
    recording = scene.recording("unity", 30, 60)
    found = orientation.ratios(
        recording.arrays["bones/pos"], chain.SKELETON.probe, skeleton.rest_volume(chain.SKELETON)
    )
    assert len(found) == 30
    assert found == pytest.approx([1.0] * 30, abs=1e-5)
    assert orientation.probe_findings(recording.arrays["bones/pos"], chain.SKELETON, 0.001) == []


def test_体積の比が線を超えたフレームだけを数える_線は台帳の値を使う() -> None:
    positions = scene.recording("unity", 3, 60).arrays["bones/pos"].astype(np.float64)
    positions[1, 3, 2] += 0.1 * 0.01
    positions[2, 3, 2] += 0.1 * 0.0005
    shifted = positions.astype(np.float32)
    assert orientation.ratios(shifted, chain.SKELETON.probe, skeleton.rest_volume(chain.SKELETON)) == pytest.approx(
        [1.0, 1.01, 1.0005], abs=1e-5
    )
    found = orientation.probe_findings(shifted, chain.SKELETON, 0.001)
    assert [finding.code for finding in found] == ["coordinates-probe"]
    assert found[0].detail.startswith(
        "1 フレームで、検算の四面体の体積が rest の 1 倍から 0.001 より離れている(最初はフレーム 1 で 1.0"
    )
    assert orientation.probe_findings(shifted, chain.SKELETON, 0.02) == []
    broken = positions.copy()
    broken[0, 0, 0] = np.nan
    assert len(orientation.probe_findings(broken.astype(np.float32), chain.SKELETON, 0.001)) == 1


def test_行列式は鏡映で負になる() -> None:
    assert orientation.determinant(header.ENGINE_TO_CANONICAL["unity"]) == -1.0
    assert orientation.determinant(header.ENGINE_TO_CANONICAL["unreal"]) == pytest.approx(-1e-6)
    assert orientation.determinant([[2.0, 0.0, 0.0], [0.0, 3.0, 0.0], [0.0, 0.0, 4.0]]) == 24.0
    assert orientation.determinant([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 10.0]]) == -3.0
    assert orientation.determinant([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]) == -1.0
    assert orientation.determinant([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]) == 1.0


def test_鏡映の行列なのに巻き順を反転していない目録は計測不成立_面の表裏が逆の軌跡を使わない(tmp_path: Path) -> None:
    recording = scene.recording("unity", 4, 60)
    kept = {**header.COORDINATES, "engine_to_canonical": header.ENGINE_TO_CANONICAL["unity"], "winding_reversed": False}
    found = examined(tmp_path / "kept", replace(recording, header={**recording.header, "coordinates": kept})).findings
    assert found == (
        Finding("coordinates-winding", "manifest.json", "行列が鏡映なのに、巻き順を反転したと書いていない"),
    )
    identity = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    flipped = {**header.COORDINATES, "engine_to_canonical": identity}
    wrong = examined(tmp_path / "flipped", replace(recording, header={**recording.header, "coordinates": flipped}))
    assert wrong.findings == (
        Finding("coordinates-hash", "manifest.json", "座標の写像の hash が、目録の行列から作った値と違う"),
        Finding("coordinates-winding", "manifest.json", "行列が鏡映でないのに、巻き順を反転したと書いている"),
    )


def test_骨格の定義が軌跡の素材と違えば計測不成立_別の体のrestで検算しない(tmp_path: Path) -> None:
    store.write(tmp_path, scene.recording("unity", 4, 60))
    other = replace(chain.SKELETON, asset_id="other")
    found = inspect.examine(store.read(tmp_path), thresholds.load(), other).findings
    assert found == (Finding("asset-mismatch", "manifest.json", "素材の hash が、渡された骨格の定義と違う"),)
    fewer = scene.recording("unity", 4, 60).arrays["bones/pos"][:, :5]
    assert orientation.probe_findings(fewer, chain.SKELETON, 0.001) == [
        Finding("asset-mismatch", "bones/pos", "骨の数が 5 で、骨格の定義の 7 と違う")
    ]


def test_位置の配列を読めなかった軌跡は目録の指摘だけを出す(tmp_path: Path) -> None:
    store.write(tmp_path, scene.recording("unity", 4, 60))
    (tmp_path / "bones/pos.npy").unlink()
    found = inspect.examine(store.read(tmp_path), thresholds.load(), chain.SKELETON).findings
    assert [finding.code for finding in found] == ["array-missing"]
    loaded = store.read(tmp_path).manifest
    assert orientation.findings(loaded, None, chain.SKELETON, 0.001) == []


def test_骨の列の取り出しは番号の順を保つ() -> None:
    values = np.arange(24, dtype=np.float32).reshape(2, 4, 3)
    assert arrays.numbers(arrays.columns(values, (3, 0))) == (
        9.0,
        10.0,
        11.0,
        0.0,
        1.0,
        2.0,
        21.0,
        22.0,
        23.0,
        12.0,
        13.0,
        14.0,
    )


def test_合成の軌跡の向きの線は仮の状態で台帳にある() -> None:
    found = thresholds.load()
    assert found.value("P01.probe_volume_rel") == 0.001
    assert found.entries["P01.probe_volume_rel"].state is thresholds.State.PROVISIONAL
