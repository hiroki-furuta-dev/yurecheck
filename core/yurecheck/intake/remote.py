from collections.abc import Sequence
from dataclasses import dataclass

from yurecheck.ext import jsonvalue, schema
from yurecheck.trace import manifest
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Status

RECORD_SCHEMA = manifest.SCHEMAS / "intake-1.0.0" / "remote_record.schema.json"
SHOWN = 12


@dataclass(frozen=True)
class RemoteRecord:
    name: str
    ok: bool
    count: int
    commit: str
    machine: str


def load(text: str) -> RemoteRecord:
    try:
        raw = jsonvalue.table(jsonvalue.parse(text))
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"別の機械の結果の記録を読めない: {error}") from error
    problems = schema.violations(manifest.load_schema(RECORD_SCHEMA), raw)
    if raw is None or problems:
        raise Rejected(
            f"別の機械の結果の記録がスキーマに合わない: {'; '.join(problems)}。"
            "直し方: 記録は手で書かず、別の機械で uv run mad remote run を実行して作る"
        )
    return RemoteRecord(
        jsonvalue.text(raw, "name"),
        raw.get("ok") is True,
        jsonvalue.integer(raw, "count"),
        jsonvalue.text(raw, "commit"),
        jsonvalue.text(raw, "machine"),
    )


def accept(record: RemoteRecord, traces: Sequence[Trace]) -> tuple[Trace, ...]:
    if not record.ok or record.count == 0:
        raise Rejected(
            f"別の機械の検査 {record.name} が落ちている(合格 {record.count} 件)。取り込まない。"
            "直し方: 別の機械での検査を通してから、結果を記録し直す"
        )
    if not traces:
        raise Rejected(
            f"別の機械の検査 {record.name} の結果に、取り込む軌跡が無い。直し方: 軌跡のフォルダを結果と一緒に渡す"
        )
    for trace in traces:
        if trace.status is not Status.ESTABLISHED:
            codes = ", ".join(sorted({finding.code for finding in trace.findings}))
            raise Rejected(
                f"計測の成立しない軌跡がある: 実行 {trace.manifest.run_id[:SHOWN]} の状態は "
                f"{trace.status.value}({codes})。取り込まない。"
                "直し方: 指摘を解消して軌跡を取り直すか、軌跡のフォルダを欠けも書き換えも無い形で渡し直す"
            )
        built = trace.manifest.receiver_commit
        if built != record.commit:
            raise Rejected(
                f"受け口のコミットと結果のコミットが合わない: 実行 {trace.manifest.run_id[:SHOWN]} の受け口は "
                f"{built[:SHOWN]}、結果の記録は {record.commit[:SHOWN]}。取り込まない。"
                "直し方: 結果を記録した commit の受け口で軌跡を取り直すか、受け口の commit で検査を実行し直す"
            )
    return tuple(traces)
