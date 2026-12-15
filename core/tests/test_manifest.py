import hashlib
from pathlib import Path

import pytest
from yurecheck.assets import skeleton
from yurecheck.ext import jsonvalue, schema
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import chain, header
from yurecheck.trace import manifest
from yurecheck.trace.manifest import ArraySpec, Chunk, FileRecord, Rejected

REQUIRED = ("dt", "frame_tags", "bones/primary", "bones/final", "bones/pos", "bones/rot")
SPEC: dict[str, Json] = {
    "dtype": "<f8",
    "shape": [2],
    "chunks": [{"path": "dt.npy", "first_row": 0, "rows": 2, "sha256": "0" * 64}],
}
RECORD: dict[str, Json] = {"sha256": "0" * 64, "bytes": 0}
FILES: dict[str, Json] = {"tick.jsonl": RECORD, "events.jsonl": RECORD, "engine_summary.json": RECORD}
TOOL = jsonvalue.table(header.STATIC["tool"]) or {}


def complete(engine: header.Engine = "unity") -> dict[str, Json]:
    return {**header.header(engine, 2, 60), "arrays": dict.fromkeys(REQUIRED, SPEC), "files": FILES}


def text(found: dict[str, Json]) -> str:
    return jsonvalue.canonical(found)


def test_目録がスキーマに合わない軌跡は読まない_形の違う記録を数値として扱わない() -> None:
    assert manifest.load(text(complete())).raw["schema"] == "yurecheck.trace/1.0.0"
    broken = complete()
    del broken["tick"]
    with pytest.raises(Rejected, match=r"目録がスキーマに合わない: \$: 'tick' is a required property"):
        manifest.load(text(broken))
    wrong = {**complete(), "tick": {"dt_num": 0}}
    with pytest.raises(Rejected, match=r"\$\.tick\.dt_num: 0 is less than the minimum of 1"):
        manifest.load(text(wrong))


def test_目録に合否の欄を足した軌跡は読まない_合否は検査の届く側だけが出す() -> None:
    with pytest.raises(Rejected, match="'verdict' was unexpected"):
        manifest.load(text({**complete(), "verdict": "pass"}))
    with pytest.raises(Rejected, match="'passed' was unexpected"):
        manifest.load(text({**complete(), "tool": {**TOOL, "passed": True}}))


def test_対応していない版の目録は読まない_版の違いを黙って読み替えない() -> None:
    with pytest.raises(Rejected, match=r"目録の版が対応していない: 'yurecheck\.trace/2\.0\.0'"):
        manifest.load(text({**complete(), "schema": "yurecheck.trace/2.0.0"}))
    with pytest.raises(Rejected, match="目録の版が対応していない: None"):
        manifest.load("{}")


def test_壊れたJSONと表でない目録は読まない() -> None:
    with pytest.raises(Rejected, match="目録を読めない: JSON として読めない"):
        manifest.load("{")
    with pytest.raises(Rejected, match="目録を読めない: 同じキーが2回ある: schema"):
        manifest.load('{"schema": 1, "schema": 2}')
    with pytest.raises(Rejected, match="目録が表でない"):
        manifest.load("[1]")


def test_軌跡を取る実行の目録は刻みと骨の配列を必ず持つ_負荷と録画の実行は持たなくてよい() -> None:
    for name in REQUIRED:
        arrays = {key: SPEC for key in REQUIRED if key != name}
        with pytest.raises(Rejected, match=f"'{name}' is a required property"):
            manifest.load(text({**complete(), "arrays": arrays}))
    for kind in ("load", "recording"):
        run = {**header.RUN, "run_id": header.digest("x"), "kind": kind}
        assert manifest.load(text({**complete(), "run": run, "arrays": {}})).raw["arrays"] == {}


def test_決まった名前以外の配列を持つ目録は読まない_置き場の取り違えを見つける() -> None:
    with pytest.raises(Rejected, match="'bones/world' does not match"):
        manifest.load(text({**complete(), "arrays": {**dict.fromkeys(REQUIRED, SPEC), "bones/world": SPEC}}))
    extra = {**dict.fromkeys(REQUIRED, SPEC), "mesh/render/skirt": SPEC, "check/body/12": SPEC, "validity/bones": SPEC}
    assert sorted(jsonvalue.table(manifest.load(text({**complete(), "arrays": extra})).raw["arrays"]) or {}) == sorted(
        extra
    )


def test_指摘が多い目録は先頭の5件と残りの数を出す_長い出力で直し方を埋もれさせない() -> None:
    broken = complete()
    for key in ("tick", "run", "tool", "asset", "config", "motion", "engine"):
        del broken[key]
    with pytest.raises(Rejected) as caught:
        manifest.load(text(broken))
    message = str(caught.value)
    assert message.count("is a required property") == 5
    assert "(ほか 2 件)。直し方: schemas/trace-1.0.0/manifest.schema.json の形に合わせて" in message
    five = {key: value for key, value in complete().items() if key not in ("tick", "run", "tool", "asset", "config")}
    with pytest.raises(Rejected) as exact:
        manifest.load(text(five))
    assert "ほか" not in str(exact.value)
    assert str(exact.value).count("is a required property") == 5


def test_スキーマの指摘は場所の順に並ぶ_実行のたびに順が変わらない() -> None:
    rules: dict[str, Json] = {
        "type": "object",
        "properties": {"b": {"type": "integer"}, "a": {"type": "string"}},
        "required": ["c"],
    }
    assert schema.violations(rules, {"b": "x", "a": 1}) == (
        "$.a: 1 is not of type 'string'",
        "$.b: 'x' is not of type 'integer'",
        "$: 'c' is a required property",
    )
    assert schema.violations(rules, {"c": 0}) == ()


def test_表でないスキーマは使わない(tmp_path: Path) -> None:
    path = tmp_path / "broken.schema.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(Rejected, match="スキーマが表でない"):
        manifest.load_schema(path)
    assert manifest.load_schema(manifest.MANIFEST_SCHEMA)["title"] == "yurecheck.trace/1.0.0 manifest"


def test_合成の軌跡の目録は両エンジンとも読める_エンジンごとの欄だけが違う() -> None:
    unity = manifest.load(text(complete("unity"))).raw
    unreal = manifest.load(text(complete("unreal"))).raw
    assert unity["engine"] == {**header.ENGINE, "name": "unity", "build": "player"}
    assert unreal["engine"] == {**header.ENGINE, "name": "unreal", "build": "game"}
    assert unity["tick"] == {**header.TICK, "dt_den": 60, "frames": 2}
    assert unity["run"] == {**header.RUN, "run_id": hashlib.sha256(b"synthetic-run/unity/2/60").hexdigest()}
    assert header.header("unity", 3, 60)["run"] != unity["run"]
    assert header.header("unity", 2, 90)["run"] != unity["run"]
    differing = sorted(key for key in unity if unity[key] != unreal[key])
    assert differing == ["coordinates", "engine", "measurement", "run"]


def test_合成の目録の座標の写像のhashは行列から決まる_行列を変えたのにhashが残ることを防ぐ() -> None:
    for engine in ("unity", "unreal"):
        found = header.header(engine, 2, 60)
        matrix = header.ENGINE_TO_CANONICAL[engine]
        assert found["coordinates"] == {**header.COORDINATES, "engine_to_canonical": matrix}
        expected = hashlib.sha256(jsonvalue.canonical(matrix).encode("utf-8")).hexdigest()
        assert found["measurement"] == {**header.MEASUREMENT, "coordinate_map_sha256": expected}


def test_目録の配列とファイルの欄は型のある値として読める() -> None:
    found = manifest.load(text(complete()))
    assert found.frames == 2
    assert (found.dt_num, found.dt_den) == (1, 60)
    assert found.asset_sha256 == skeleton.sha256(chain.SKELETON)
    assert found.engine_to_canonical == (
        (-1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    assert found.winding_reversed is True
    measurement = jsonvalue.table(found.raw["measurement"]) or {}
    assert found.coordinate_map_sha256 == measurement["coordinate_map_sha256"]
    flat = {
        **complete(),
        "coordinates": {
            **header.COORDINATES,
            "engine_to_canonical": header.ENGINE_TO_CANONICAL["unity"],
            "winding_reversed": False,
        },
    }
    assert manifest.load(text(flat)).winding_reversed is False
    assert found.arrays["dt"] == ArraySpec("<f8", (2,), (Chunk("dt.npy", 0, 2, "0" * 64),))
    assert sorted(found.arrays) == sorted(REQUIRED)
    assert found.files["tick.jsonl"] == FileRecord("0" * 64, 0)
    assert sorted(found.files) == ["engine_summary.json", "events.jsonl", "tick.jsonl"]


def test_実行のフォルダの外を指す配列の置き場は読まない_目録で別の場所のファイルを読ませない() -> None:
    for path in ("../dt.npy", "bones/../../dt.npy", "./dt.npy", "/tmp/dt.npy", "bones/.."):
        spec = {**SPEC, "chunks": [{"path": path, "first_row": 0, "rows": 2, "sha256": "0" * 64}]}
        with pytest.raises(Rejected, match="does not match"):
            manifest.load(text({**complete(), "arrays": {**dict.fromkeys(REQUIRED, SPEC), "dt": spec}}))
    spec = {**SPEC, "chunks": [{"path": "mesh/render/skirt/000000.npy", "first_row": 0, "rows": 2, "sha256": "0" * 64}]}
    loaded = manifest.load(text({**complete(), "arrays": {**dict.fromkeys(REQUIRED, SPEC), "dt": spec}}))
    assert loaded.arrays["dt"].chunks[0].path == "mesh/render/skirt/000000.npy"


def test_目録の道具と受け口と実行の欄は型のある値として読める_判定が生の表を読まない() -> None:
    found = manifest.load(text(complete("unreal")))
    assert found.run_id == jsonvalue.text(jsonvalue.member(found.raw, "run"), "run_id")
    assert len(found.run_id) == 64
    assert found.engine_name == "unreal"
    assert found.tool_enabled is True
    assert found.tool_determinism == "deterministic"
    assert found.output_delay_ticks == 0
    assert found.reference_library_sha256 == header.digest("synthetic-reference-library")
    assert found.receiver_commit == "0" * 40
    assert found.motion_mode == "P"
    changed = {
        **complete(),
        "tool": {
            **TOOL,
            "enabled": False,
            "determinism": "tolerance",
            "output_delay_ticks": 3,
            "reference_library_sha256": None,
        },
        "receiver": {"name": "synthetic", "version": "0.0.0", "commit": "ab" * 20},
        "motion": {**jsonvalue.member(complete(), "motion"), "mode": "R"},
    }
    other = manifest.load(text(changed))
    assert other.engine_name == "unity"
    assert other.tool_enabled is False
    assert other.tool_determinism == "tolerance"
    assert other.output_delay_ticks == 3
    assert other.reference_library_sha256 is None
    assert other.receiver_commit == "ab" * 20
    assert other.motion_mode == "R"
