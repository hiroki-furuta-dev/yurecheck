import math
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ext import jsonvalue, stats
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge.standards import Load
from yurecheck.trace.manifest import Rejected

FILE = "timing.json"
SCHEMA_ID = "yurecheck.timing/1.0.0"
KEYS = ["gpu_ms", "schema", "step_ms"]
SHARES = (0.5, 0.95, 1.0)


@dataclass(frozen=True)
class StepTiming:
    step_ms: tuple[float, ...]
    gpu_ms: float | None


@dataclass(frozen=True)
class Spent:
    cpu_p50_ms: float
    cpu_p95_ms: float
    cpu_max_ms: float
    gpu_ms: float | None


def milliseconds(value: Json, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise Rejected(f"{where} が数でない({value!r})。直し方: 経過時間を ms の数で書く")
    try:
        found = float(value)
    except OverflowError:
        found = math.inf
    if not (math.isfinite(found) and found >= 0.0):
        raise Rejected(f"{where} が有限の 0 以上の数でない。直し方: 逆に進まない時計で測った経過時間を ms で書く")
    return found


def load(text: str) -> StepTiming:
    try:
        raw = jsonvalue.table(jsonvalue.parse(text))
        if raw is None or raw.get("schema") != SCHEMA_ID or sorted(raw) != KEYS:
            raise Rejected(
                f"{FILE} の形が違う。直し方: schema に {SCHEMA_ID} を書き、欄を {'・'.join(KEYS)} だけにする"
            )
        steps = jsonvalue.sequence(raw, "step_ms")
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"{FILE} を読めない: {error}") from error
    if not steps:
        raise Rejected("step_ms が空。直し方: 1 刻み以上を流して、刻みごとの処理時間を書く")
    gpu = raw["gpu_ms"]
    return StepTiming(
        tuple(milliseconds(value, f"step_ms[{index}]") for index, value in enumerate(steps)),
        None if gpu is None else milliseconds(gpu, "gpu_ms"),
    )


def read(directory: Path) -> StepTiming:
    path = directory / FILE
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"処理時間を読めない: {path}。直し方: 処理時間を測る実行の結果のフォルダを渡す") from error
    return load(text)


def spent(found: StepTiming) -> Spent:
    middle, high, most = stats.quantiles(found.step_ms, SHARES)
    return Spent(middle, high, most, found.gpu_ms)


def burden(on: StepTiming, off: StepTiming | None = None) -> Load:
    used = spent(on)
    added = None if on.gpu_ms is None or off is None or off.gpu_ms is None else on.gpu_ms - off.gpu_ms
    return Load(used.cpu_p50_ms, used.cpu_p95_ms, added)
