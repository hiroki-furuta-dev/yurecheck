import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace import layout, manifest, npy, ticks
from yurecheck.trace.manifest import ArraySpec, Manifest, Rejected
from yurecheck.trace.verdict import Finding, Status

MANIFEST_FILE = "manifest.json"
TICK_FILE = "tick.jsonl"
EVENTS_FILE = "events.jsonl"
SUMMARY_FILE = "engine_summary.json"


@dataclass(frozen=True)
class Recording:
    header: Mapping[str, Json]
    arrays: Mapping[str, Values]
    ticks: Sequence[Mapping[str, Json]]
    events: Sequence[Mapping[str, Json]]
    summary: Mapping[str, Json]


@dataclass(frozen=True)
class Trace:
    directory: Path
    manifest: Manifest
    arrays: Mapping[str, Values]
    ticks: tuple[Mapping[str, Json], ...]
    findings: tuple[Finding, ...]

    @property
    def status(self) -> Status:
        return Status.NOT_ESTABLISHED if self.findings else Status.ESTABLISHED


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lines(rows: Sequence[Mapping[str, Json]]) -> bytes:
    return "".join(jsonvalue.canonical(row) for row in rows).encode("utf-8")


def encoded(name: str, values: Values) -> bytes:
    found = layout.of(name)
    if found is None:
        raise Rejected(f"決まった名前の配列でない: {name}。直し方: 配列の名前を、形式の決まりの名前にする")
    return npy.encode(arrays.block(values, found.descr))


def files(recording: Recording) -> Mapping[str, bytes]:
    payload = {f"{name}.npy": encoded(name, values) for name, values in sorted(recording.arrays.items())}
    listed: dict[str, Json] = {
        name: {
            "dtype": npy.decode(payload[f"{name}.npy"]).descr,
            "shape": list(arrays.shape(values)),
            "chunks": [
                {
                    "path": f"{name}.npy",
                    "first_row": 0,
                    "rows": arrays.shape(values)[0],
                    "sha256": digest(payload[f"{name}.npy"]),
                }
            ],
        }
        for name, values in sorted(recording.arrays.items())
    }
    side = {
        TICK_FILE: lines(recording.ticks),
        EVENTS_FILE: lines(recording.events),
        SUMMARY_FILE: jsonvalue.canonical(recording.summary).encode("utf-8"),
    }
    recorded: dict[str, Json] = {name: {"sha256": digest(data), "bytes": len(data)} for name, data in side.items()}
    text = jsonvalue.canonical({**recording.header, "arrays": listed, "files": recorded})
    manifest.load(text)
    return {**payload, **side, MANIFEST_FILE: text.encode("utf-8")}


def write(directory: Path, recording: Recording) -> None:
    for name, data in files(recording).items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def chunk_block(directory: Path, name: str, spec: ArraySpec, index: int, first_row: int) -> npy.Block | Finding:
    chunk = spec.chunks[index]
    where = f"{name}[{index}]"
    if chunk.first_row != first_row:
        return Finding(
            "array-chunks", where, f"先頭の行が {chunk.first_row} で、前のチャンクの終わり {first_row} と続かない"
        )
    try:
        raw = (directory / chunk.path).read_bytes()
    except OSError:
        return Finding("array-missing", where, f"ファイルを読めない: {chunk.path}")
    if digest(raw) != chunk.sha256:
        return Finding("array-sha256", where, f"{chunk.path} の SHA-256 が目録と違う")
    try:
        block = npy.decode(raw)
    except npy.MalformedArray as error:
        return Finding("array-malformed", where, f"{chunk.path}: {error}")
    if block.descr != spec.dtype:
        return Finding("array-dtype", where, f"{chunk.path} の型が {block.descr} で、目録の {spec.dtype} と違う")
    if block.shape != (chunk.rows, *spec.shape[1:]):
        return Finding(
            "array-shape", where, f"{chunk.path} の形が {block.shape} で、目録の {(chunk.rows, *spec.shape[1:])} と違う"
        )
    return block


def load_array(directory: Path, name: str, spec: ArraySpec) -> Values | Finding:
    parts: list[Values] = []
    rows = 0
    for index in range(len(spec.chunks)):
        found = chunk_block(directory, name, spec, index, rows)
        if isinstance(found, Finding):
            return found
        parts.append(arrays.view(found))
        rows += found.shape[0]
    if rows != spec.shape[0]:
        return Finding("array-chunks", name, f"チャンクの行の合計が {rows} で、目録の形 {spec.shape} と違う")
    return arrays.join(parts)


def layout_findings(found: Manifest) -> list[Finding]:
    problems = [
        Finding("array-layout", name, problem)
        for name, spec in found.arrays.items()
        if (problem := layout.problem(name, spec.dtype, spec.shape, found.frames)) is not None
    ]
    bones = {name: found.arrays[name].shape[1:2] for name in layout.BONE_ARRAYS if name in found.arrays}
    if len(set(bones.values())) > 1:
        counts = ", ".join(f"{name}={shape[0]}" for name, shape in bones.items() if shape)
        problems.append(Finding("array-layout", "bones", f"骨の数が配列ごとに違う: {counts}"))
    return problems


def file_findings(directory: Path, found: Manifest) -> list[Finding]:
    problems: list[Finding] = []
    for name, record in found.files.items():
        try:
            data = (directory / name).read_bytes()
        except OSError:
            problems.append(Finding("file-missing", name, f"ファイルを読めない: {name}"))
            continue
        if digest(data) != record.sha256 or len(data) != record.size:
            problems.append(Finding("file-sha256", name, f"{name} の SHA-256 か大きさが目録と違う"))
    return problems


def ledger(directory: Path, frames: int) -> ticks.Ledger:
    try:
        text = (directory / TICK_FILE).read_text(encoding="utf-8")
    except OSError:
        return ticks.Ledger((), ())
    except UnicodeDecodeError:
        return ticks.Ledger((), (Finding("tick-malformed", TICK_FILE, "UTF-8 として読めない"),))
    return ticks.read(text, frames)


def read(directory: Path) -> Trace:
    try:
        text = (directory / MANIFEST_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(
            f"目録を読めない: {directory / MANIFEST_FILE}。直し方: 実行のフォルダに {MANIFEST_FILE} があるかを確かめる"
        ) from error
    found = manifest.load(text)
    findings = [*layout_findings(found), *file_findings(directory, found)]
    loaded: dict[str, Values] = {}
    for name, spec in found.arrays.items():
        values = load_array(directory, name, spec)
        if isinstance(values, Finding):
            findings.append(values)
        elif layout.readable(name, spec.dtype, spec.shape):
            loaded[name] = values
    rows = ledger(directory, found.frames)
    return Trace(directory, found, loaded, rows.rows, (*findings, *rows.findings))
