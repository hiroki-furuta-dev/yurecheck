import ast
from pathlib import Path

import pytest
from yurecheck.engine import timing
from yurecheck.engine.timing import Spent, StepTiming
from yurecheck.ext import arrays
from yurecheck.judge import cloth, standards, thresholds
from yurecheck.judge.standards import Budget, Load
from yurecheck.ruler import vectors
from yurecheck.synthetic import jobs
from yurecheck.trace import store
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.verdict import Outcome

WRITTEN = '{"gpu_ms":null,"schema":"yurecheck.timing/1.0.0","step_ms":[1.5,0.25,0.5,4.0]}\n'


def text(steps: str, gpu: str = "null", schema: str = timing.SCHEMA_ID) -> str:
    return f'{{"gpu_ms":{gpu},"schema":"{schema}","step_ms":{steps}}}'


def test_受け口が書くtiming_jsonのバイト列を読んでそのまま予算の判定へ渡す(tmp_path: Path) -> None:
    (tmp_path / timing.FILE).write_bytes(WRITTEN.encode("utf-8"))
    found = timing.read(tmp_path)
    assert found == StepTiming((1.5, 0.25, 0.5, 4.0), None)
    judged = standards.timed(timing.burden(found), Budget(cpu_ms=3.7, gpu_ms=1.0))
    assert (judged.cpu.outcome, judged.gpu.outcome) == (Outcome.PASS, Outcome.NOT_OBSERVED)
    assert judged.cpu.detail.startswith("3.625 ms / 予算 3.700 ms")
    assert standards.timed(timing.burden(found), Budget(cpu_ms=3.6)).cpu.outcome is Outcome.FAIL


def test_中央値とp95と最大は並べ替えた値の間を線形に補って出す_測った順に依らない() -> None:
    steps = tuple(float(value) for value in range(100, -1, -1))
    assert timing.spent(StepTiming(steps, 2.5)) == Spent(50.0, 95.0, 100.0, 2.5)
    pair = timing.spent(StepTiming((3.0, 1.0), None))
    assert (pair.cpu_p50_ms, pair.cpu_max_ms, pair.gpu_ms) == (2.0, 3.0, None)
    assert pair.cpu_p95_ms == pytest.approx(2.9, rel=0, abs=1e-12)
    assert timing.spent(StepTiming((0.0,), None)) == Spent(0.0, 0.0, 0.0, None)


def test_GPUの差分は道具を入れた実行と切った実行の両方で測れたときだけ出す_1回の実測を差分にしない() -> None:
    on, off = timing.load(text("[1, 1]", "3.5")), timing.load(text("[0.0]", "4"))
    blind = StepTiming((1.0,), None)
    assert timing.burden(on, off) == Load(1.0, 1.0, -0.5)
    assert timing.burden(on) == Load(1.0, 1.0, None)
    assert timing.burden(on, blind) == Load(1.0, 1.0, None)
    assert timing.burden(blind, off) == Load(1.0, 1.0, None)


@pytest.mark.parametrize(
    ("written", "reason"),
    [
        (text("[]"), "step_ms が空"),
        (text("[1.0, NaN]"), "JSON に無い値"),
        (text("[1.0, Infinity]"), "JSON に無い値"),
        (text("[1e999]"), "有限の数でない"),
        (text(f"[1{'0' * 400}]"), r"step_ms\[0\] が有限の 0 以上の数でない"),
        (text("[0.0, -0.001]"), r"step_ms\[1\] が有限の 0 以上の数でない"),
        (text("[true]"), r"step_ms\[0\] が数でない"),
        (text('["1.0"]'), r"step_ms\[0\] が数でない"),
        (text("[null]"), r"step_ms\[0\] が数でない"),
        (text("1.0"), "step_ms が配列でない"),
        (text("[1.0]", "-1.0"), "gpu_ms が有限の 0 以上の数でない"),
        (text("[1.0]", "[1.0]"), "gpu_ms が数でない"),
        (text("[1.0]", schema="yurecheck.timing/2.0.0"), "形が違う"),
        ('{"schema":"yurecheck.timing/1.0.0","step_ms":[1.0]}', "形が違う"),
        ('{"extra":1,"gpu_ms":null,"schema":"yurecheck.timing/1.0.0","step_ms":[1.0]}', "形が違う"),
        ("[1.0]", "形が違う"),
        ("{", "JSON として読めない"),
    ],
)
def test_壊れた処理時間のファイルは直し方を添えて拒む(written: str, reason: str) -> None:
    with pytest.raises(Rejected, match=rf"(?s){reason}.*直し方: "):
        timing.load(written)


def test_処理時間のファイルが無いか文字として読めなければ拒む_0msと見なさない(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match="処理時間を読めない"):
        timing.read(tmp_path)
    (tmp_path / timing.FILE).write_bytes(b"\xff")
    with pytest.raises(Rejected, match="処理時間を読めない"):
        timing.read(tmp_path)


def received(directory: Path) -> Trace:
    for line in (vectors.DIRECTORY / "job_cloth.vectors").read_text(encoding="utf-8").splitlines():
        word, *rest = line.split(" ")
        if word == "expect":
            path = directory / rest[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes.fromhex(rest[1][1:]))
    (directory / timing.FILE).write_bytes(WRITTEN.encode("utf-8"))
    return store.read(directory)


def test_CSharpとCppが書くのと同じバイト列の布の軌跡を読んで布の判定まで通す(tmp_path: Path) -> None:
    lines = thresholds.load()
    trace = received(tmp_path)
    assert trace.findings == ()
    solver, render = trace.arrays["mesh/solver/yrcf"], trace.arrays["mesh/render/yrcf"]
    assert (arrays.shape(solver), arrays.shape(render)) == ((4, 4, 3), (4, 4, 3))
    assert arrays.path(solver, 2)[3] == (1.0, 1.5, 0.9375)
    assert arrays.path(render, 2)[3] == (1.0, 1.5 + jobs.LIFT_M, 0.9375)
    assert arrays.path(trace.arrays["mesh/render/cape@0.1-b_2"], 0)[1] == (-0.375, 1.125, 0.625)
    assert cloth.stretch(trace, "yrcf", jobs.PATCH, 0.0, lines).outcome is Outcome.PASS
    assert cloth.particles(trace, "yrcf", lines).outcome is Outcome.PASS
    assert cloth.particles(trace, "cape@0.1-b_2", lines).outcome is Outcome.NOT_OBSERVED


def test_処理時間の読み取りは物差しとNumPyを直に呼ばない() -> None:
    tree = ast.parse(Path(timing.__file__).read_text(encoding="utf-8"))
    modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {entry.name for node in ast.walk(tree) if isinstance(node, ast.Import) for entry in node.names}
    assert not [name for name in modules if name.startswith(("yurecheck.ruler", "numpy"))]
