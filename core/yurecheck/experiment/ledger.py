import hashlib
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from pathlib import Path

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge.standards import Tool
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected

SCHEMA_ID = "yurecheck.experiments/1.0.0"
EXECUTION_ID = "yurecheck.execution/1.0.0"
DIGEST = re.compile(r"[0-9a-f]{64}")
NOT_WORD = re.compile(r"[^a-z0-9]+")


class Axis(Enum):
    A_BEFORE_AFTER = "A"
    B_PROVENANCE = "B"
    C_UNSEEN = "C"
    D_TOOLS_IN_ENGINE = "D"
    E_CROSS_ENGINE = "E"


class Cross(Enum):
    E0_PRIMARY = "E0"
    E1_REFERENCE = "E1"
    E2_EXISTING_PAIR = "E2"
    E3_ACROSS_TOOLS = "E3"
    E4_MATCHED = "E4"
    E5_CORE_PORTABILITY = "E5"


class Origin(StrEnum):
    DEFAULT = "default"
    AUTO = "auto"
    LLM = "llm"
    HAIRDECK = "hairdeck"
    YURECHECK = "yurecheck"


class Familiarity(StrEnum):
    KNOWN = "known"
    UNSEEN = "unseen"


class Engine(StrEnum):
    UNITY = "unity"
    UNREAL = "unreal"


class Mode(StrEnum):
    R = "R"
    P = "P"


UNITY = frozenset({Engine.UNITY})
UNREAL = frozenset({Engine.UNREAL})
HOMES: Mapping[Tool, frozenset[Engine]] = {
    Tool.PHYSBONE: UNITY,
    Tool.UNIVRM: UNITY,
    Tool.MAGICA_CLOTH_2: UNITY,
    Tool.REFERENCE: UNITY | UNREAL,
    Tool.VRM4U: UNREAL,
    Tool.KAWAII_PHYSICS: UNREAL,
    Tool.ANIM_DYNAMICS: UNREAL,
    Tool.CHAOS_CLOTH: UNREAL,
    Tool.CHIFFON: UNREAL,
}
PAIRS: Mapping[Cross, tuple[tuple[Tool | None, Tool | None], ...]] = {
    Cross.E0_PRIMARY: ((None, None),),
    Cross.E1_REFERENCE: ((Tool.REFERENCE, Tool.REFERENCE),),
    Cross.E2_EXISTING_PAIR: ((Tool.UNIVRM, Tool.VRM4U),),
    Cross.E3_ACROSS_TOOLS: (
        (Tool.UNIVRM, Tool.KAWAII_PHYSICS),
        (Tool.MAGICA_CLOTH_2, Tool.CHAOS_CLOTH),
        (Tool.MAGICA_CLOTH_2, Tool.CHIFFON),
    ),
    Cross.E4_MATCHED: ((Tool.UNIVRM, Tool.KAWAII_PHYSICS),),
}


def is_physbone(name: str) -> bool:
    return "physbone" in NOT_WORD.sub("", name.lower())


def guard(tool: str, engine: str, axis: Axis | None = None) -> None:
    if not is_physbone(tool):
        return
    if axis is Axis.E_CROSS_ENGINE or engine != Engine.UNITY:
        where = "軸 E" if axis is Axis.E_CROSS_ENGINE else f"エンジン {engine}"
        raise Rejected(
            f"PhysBone を{where}の比較に入れようとした(VRChat の SDK 規約 4.3(h)、設計 J50)。"
            "直し方: PhysBone の行を消すか、Unity の中だけの比較(軸 E 以外)に移す"
        )


def digested(label: str, value: str) -> None:
    if DIGEST.fullmatch(value) is None:
        raise Rejected(f"{label} の hash {value!r} が SHA-256 でない。直し方: 小文字の16進 64 桁で書く")


def filled(label: str, value: str) -> None:
    if not value.strip():
        raise Rejected(f"{label} が空。直し方: {label} を書く")


def positive(label: str, value: float) -> None:
    if not 0.0 < value < math.inf:
        raise Rejected(f"{label} が {value} で、正の有限の数でない。直し方: 正の数を書く")


@dataclass(frozen=True)
class Subject:
    name: str
    sha256: str
    familiarity: Familiarity

    def __post_init__(self) -> None:
        filled("体か動きの名前", self.name)
        digested(self.name, self.sha256)


@dataclass(frozen=True)
class Generation:
    model: str
    prompt_sha256: str
    temperature: float
    index: int
    attempts: int

    def __post_init__(self) -> None:
        filled("LLM のモデル版", self.model)
        digested("LLM の指示文", self.prompt_sha256)
        if not 0.0 <= self.temperature < math.inf:
            raise Rejected(f"LLM の温度 {self.temperature} が 0 以上の有限の数でない。直し方: 生成に使った温度を書く")
        if not 0 <= self.index < self.attempts:
            raise Rejected(
                f"LLM の生成の番号 {self.index} が、回数 {self.attempts} の中に無い。"
                "直し方: 生成した回数を attempts に、0 から数えた何回目かを index に書く"
            )


@dataclass(frozen=True)
class Config:
    origin: Origin
    sha256: str
    generation: Generation | None = None

    def __post_init__(self) -> None:
        digested("設定", self.sha256)
        if self.origin is Origin.LLM and self.generation is None:
            raise Rejected(
                "出どころが LLM の設定に、生成の記録が無い。"
                "直し方: generation に、モデル版・指示文の hash・温度・何回目か・回数を書く"
            )
        if self.origin is not Origin.LLM and self.generation is not None:
            raise Rejected(
                f"出どころが {self.origin} の設定に、LLM の生成の記録がある。直し方: 出どころを llm にするか、記録を消す"
            )


@dataclass(frozen=True)
class Runtime:
    engine: Engine
    version: str
    build: str
    render: str
    receiver: str

    def __post_init__(self) -> None:
        for label, value in (
            ("エンジンの版", self.version),
            ("エンジンのビルド", self.build),
            ("描画の有無", self.render),
            ("受け口の commit", self.receiver),
        ):
            filled(label, value)


@dataclass(frozen=True)
class Instrument:
    tool: Tool
    version: str
    solver: str
    enabled: bool = True

    def __post_init__(self) -> None:
        filled("道具の版", self.version)
        filled("道具の計算のモード", self.solver)

    @property
    def used(self) -> Tool | None:
        return self.tool if self.enabled else None


@dataclass(frozen=True)
class Forces:
    gravity: Vector = (0.0, -9.81, 0.0)
    wind: Vector = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        if not all(map(math.isfinite, (*self.gravity, *self.wind))):
            raise Rejected("重力か風に有限でない数がある。直し方: m/s² と m/s の有限の数で書く")


@dataclass(frozen=True)
class Condition:
    body: Subject
    motion: Subject
    config: Config
    runtime: Runtime
    instrument: Instrument
    mode: Mode
    fps: int
    forces: Forces = Forces()
    scale: float = 1.0
    speed: float = 1.0
    seed: int = 0
    repeat: int = 0

    def __post_init__(self) -> None:
        for label, value in (("fps", self.fps), ("拡大縮小", self.scale), ("動きの速さ", self.speed)):
            positive(label, value)
        if self.repeat < 0 or self.seed < 0:
            raise Rejected("反復の番号か種が負。直し方: 0 以上の整数で書く")
        guard(self.instrument.tool.value, self.runtime.engine)
        if self.runtime.engine not in HOMES[self.instrument.tool]:
            raise Rejected(
                f"{self.instrument.tool.value} は {self.runtime.engine} の道具でない。"
                "直し方: 道具とエンジンの組を、道具の動くエンジンに合わせる"
            )

    @property
    def execution_id(self) -> str:
        return hashlib.sha256(jsonvalue.canonical(material(self)).encode("utf-8")).hexdigest()


def vector(values: Vector) -> list[Json]:
    return [value + 0.0 for value in values]


def surroundings(found: Condition) -> dict[str, Json]:
    return {
        "body_sha256": found.body.sha256,
        "motion_sha256": found.motion.sha256,
        "mode": str(found.mode),
        "fps": found.fps,
        "gravity": vector(found.forces.gravity),
        "wind": vector(found.forces.wind),
        "scale": float(found.scale),
        "speed": float(found.speed),
        "seed": found.seed,
        "repeat": found.repeat,
    }


def machinery(found: Condition) -> dict[str, Json]:
    return {
        "engine": str(found.runtime.engine),
        "engine_version": found.runtime.version,
        "build": found.runtime.build,
        "render": found.runtime.render,
        "receiver": found.runtime.receiver,
        "tool": found.instrument.tool.value,
        "tool_version": found.instrument.version,
        "solver": found.instrument.solver,
        "tool_enabled": found.instrument.enabled,
    }


def material(found: Condition) -> dict[str, Json]:
    return {
        "schema": EXECUTION_ID,
        **surroundings(found),
        **machinery(found),
        "config_sha256": found.config.sha256,
    }


def key(value: Mapping[str, Json]) -> str:
    return jsonvalue.canonical(value)


@dataclass(frozen=True)
class Entry:
    axis: Axis
    condition: Condition
    cross: Cross | None = None

    def __post_init__(self) -> None:
        instrument = self.condition.instrument
        guard(instrument.tool.value, self.condition.runtime.engine, self.axis)
        if (self.axis is Axis.E_CROSS_ENGINE) != (self.cross is not None):
            raise Rejected("軸 E の行と、E0〜E5 の種類の有無が合わない。直し方: cross は軸 E の行にだけ、必ず書く")
        if self.axis is not Axis.E_CROSS_ENGINE and not instrument.enabled:
            raise Rejected("道具を切った行が軸 E の外にある。直し方: 道具を切った対照は E0 の行にする")
        pairs = PAIRS.get(self.cross) if self.cross is not None else None
        if pairs is None:
            return
        side = 0 if self.condition.runtime.engine is Engine.UNITY else 1
        if instrument.used not in {pair[side] for pair in pairs}:
            shown = instrument.tool.value if instrument.enabled else "道具なし"
            raise Rejected(
                f"{self.cross.value if self.cross else ''} に {self.condition.runtime.engine} の {shown} は入らない。"
                "直し方: E0 は道具を切り、E1 は参照、E2〜E4 は設計で決めた道具の対にする"
            )

    @property
    def execution_id(self) -> str:
        return self.condition.execution_id

    @property
    def identity(self) -> tuple[Axis, Cross | None, Origin, Generation | None, str]:
        config = self.condition.config
        return (self.axis, self.cross, config.origin, config.generation, self.execution_id)


@dataclass(frozen=True)
class Reuse:
    row: int
    source: int
    execution_id: str


@dataclass(frozen=True)
class Accounts:
    logical: int
    executions: int
    reuses: tuple[Reuse, ...]


@dataclass(frozen=True)
class Ledger:
    entries: tuple[Entry, ...]

    def __post_init__(self) -> None:
        validate(self.entries)

    @property
    def accounts(self) -> Accounts:
        first: dict[str, int] = {}
        reuses: list[Reuse] = []
        for row, entry in enumerate(self.entries):
            source = first.setdefault(entry.execution_id, row)
            if source != row:
                reuses.append(Reuse(row, source, entry.execution_id))
        return Accounts(len(self.entries), len(first), tuple(reuses))


def validate(entries: Sequence[Entry]) -> None:
    if not entries:
        raise Rejected("実験の台帳に行が無い。直し方: 比べる条件を1行以上書く")
    seen: dict[tuple[Axis, Cross | None, Origin, Generation | None, str], int] = {}
    for row, entry in enumerate(entries):
        source = seen.setdefault(entry.identity, row)
        if source != row:
            raise Rejected(
                f"台帳の {row + 1} 行目が {source + 1} 行目と同じ軸・同じ条件。直し方: 片方を消すか、反復の番号を変える"
            )
    familiar(entries)
    unpicked(entries)


def familiar(entries: Sequence[Entry]) -> None:
    for label, subjects in (
        ("体", [entry.condition.body for entry in entries]),
        ("動き", [entry.condition.motion for entry in entries]),
    ):
        known: dict[str, Familiarity] = {}
        for subject in subjects:
            if known.setdefault(subject.sha256, subject.familiarity) is not subject.familiarity:
                raise Rejected(
                    f"{label} {subject.name} が、既知の行と未知の行の両方にある。"
                    "直し方: 調整に使ったものは全部の行で known にし、未知の行には使っていないものを書く"
                )


def unpicked(entries: Sequence[Entry]) -> None:
    found: dict[tuple[Axis, Cross | None, str, str, str, float, int], set[int]] = {}
    for entry in entries:
        made = entry.condition.config.generation
        if made is not None:
            place = key({**surroundings(entry.condition), **machinery(entry.condition)})
            group = (entry.axis, entry.cross, place, made.model, made.prompt_sha256, made.temperature, made.attempts)
            found.setdefault(group, set()).add(made.index)
    for group, indexes in found.items():
        attempts = group[-1]
        if len(indexes) != attempts:
            missing = sorted(set(range(attempts)) - indexes)
            raise Rejected(
                f"LLM の {attempts} 回の生成のうち、{missing} 回目の行が無い(0 から数える)。"
                "直し方: 良いものを選ばず、生成した回数分の行を全部書く"
            )


def generation_record(found: Generation | None) -> Json:
    if found is None:
        return None
    return {
        "model": found.model,
        "prompt_sha256": found.prompt_sha256,
        "temperature": found.temperature,
        "index": found.index,
        "attempts": found.attempts,
    }


def subject_record(found: Subject) -> dict[str, Json]:
    return {"name": found.name, "sha256": found.sha256, "familiarity": str(found.familiarity)}


def record(entry: Entry) -> dict[str, Json]:
    found = entry.condition
    return {
        "axis": entry.axis.value,
        "cross": None if entry.cross is None else entry.cross.value,
        "execution_id": entry.execution_id,
        "body": subject_record(found.body),
        "motion": subject_record(found.motion),
        "config": {
            "origin": str(found.config.origin),
            "sha256": found.config.sha256,
            "generation": generation_record(found.config.generation),
        },
        "runtime": {
            "engine": str(found.runtime.engine),
            "version": found.runtime.version,
            "build": found.runtime.build,
            "render": found.runtime.render,
            "receiver": found.runtime.receiver,
        },
        "instrument": {
            "tool": found.instrument.tool.value,
            "version": found.instrument.version,
            "solver": found.instrument.solver,
            "enabled": found.instrument.enabled,
        },
        "mode": str(found.mode),
        "fps": found.fps,
        "gravity": list(found.forces.gravity),
        "wind": list(found.forces.wind),
        "scale": found.scale,
        "speed": found.speed,
        "seed": found.seed,
        "repeat": found.repeat,
    }


def choice[Kind: Enum](kind: type[Kind], found: Mapping[str, Json], name: str) -> Kind:
    value = jsonvalue.text(found, name)
    known: list[str] = []
    for member in kind:
        own: object = member.value
        if own == value:
            return member
        known.append(str(own))
    raise Rejected(f"{name} の値 {value!r} は決まりに無い。直し方: {'、'.join(known)} のどれかを書く")


def required(found: Mapping[str, Json], name: str) -> float:
    if name not in found:
        raise Rejected(f"必須の項目 {name} が無い。直し方: {name} を数で書く")
    return jsonvalue.number(found, name, 0.0)


def triple(found: Mapping[str, Json], name: str) -> Vector:
    x, y, z = jsonvalue.vector({name: jsonvalue.sequence(found, name)}, name, (0.0, 0.0, 0.0))
    return (x, y, z)


def subject(found: Mapping[str, Json]) -> Subject:
    return Subject(
        jsonvalue.text(found, "name"), jsonvalue.text(found, "sha256"), choice(Familiarity, found, "familiarity")
    )


def config(found: Mapping[str, Json]) -> Config:
    made = None if found.get("generation") is None else jsonvalue.member(found, "generation")
    return Config(
        choice(Origin, found, "origin"),
        jsonvalue.text(found, "sha256"),
        None
        if made is None
        else Generation(
            jsonvalue.text(made, "model"),
            jsonvalue.text(made, "prompt_sha256"),
            required(made, "temperature"),
            jsonvalue.integer(made, "index"),
            jsonvalue.integer(made, "attempts"),
        ),
    )


def condition(raw: Mapping[str, Json]) -> Condition:
    runtime = jsonvalue.member(raw, "runtime")
    instrument = jsonvalue.member(raw, "instrument")
    return Condition(
        subject(jsonvalue.member(raw, "body")),
        subject(jsonvalue.member(raw, "motion")),
        config(jsonvalue.member(raw, "config")),
        Runtime(
            choice(Engine, runtime, "engine"),
            jsonvalue.text(runtime, "version"),
            jsonvalue.text(runtime, "build"),
            jsonvalue.text(runtime, "render"),
            jsonvalue.text(runtime, "receiver"),
        ),
        Instrument(
            choice(Tool, instrument, "tool"),
            jsonvalue.text(instrument, "version"),
            jsonvalue.text(instrument, "solver"),
            instrument.get("enabled") is True,
        ),
        choice(Mode, raw, "mode"),
        jsonvalue.integer(raw, "fps"),
        Forces(triple(raw, "gravity"), triple(raw, "wind")),
        required(raw, "scale"),
        required(raw, "speed"),
        jsonvalue.integer(raw, "seed"),
        jsonvalue.integer(raw, "repeat"),
    )


def entry(raw: Mapping[str, Json]) -> Entry:
    cross = None if raw.get("cross") is None else choice(Cross, raw, "cross")
    found = Entry(choice(Axis, raw, "axis"), condition(raw), cross)
    if raw.get("execution_id") != found.execution_id:
        raise Rejected(
            "execution_id が、行の条件から計算した値と違う。条件を後から変えた行は、前の実行を再利用できない。"
            f"直し方: 変えた条件で流し直し、execution_id を {found.execution_id} にする"
        )
    if record(found) != raw:
        raise Rejected("決まりに無い項目か、形の違う項目がある。直し方: record の書き出しと同じ項目だけを書く")
    return found


def text(found: Ledger) -> str:
    rows = [jsonvalue.canonical(record(one)).strip() for one in found.entries]
    listed = ",\n".join(rows)
    return f'{{"schema":"{SCHEMA_ID}","entries":[\n{listed}\n]}}\n'


def parse(content: str) -> Ledger:
    try:
        raw = jsonvalue.table(jsonvalue.parse(content))
        if raw is None or raw.get("schema") != SCHEMA_ID:
            raise Rejected(f"実験の台帳の版が対応していない。直し方: schema に {SCHEMA_ID} を書いた表にする")
        rows = jsonvalue.tables(raw, "entries")
    except jsonvalue.MalformedJson as error:
        raise Rejected(f"実験の台帳を読めない: {error}") from error
    return Ledger(tuple(numbered(row, found) for row, found in enumerate(rows, start=1)))


def numbered(row: int, raw: Mapping[str, Json]) -> Entry:
    try:
        return entry(raw)
    except (Rejected, jsonvalue.MalformedJson) as error:
        raise Rejected(f"台帳の {row} 行目: {error}") from error


def save(path: Path, found: Ledger) -> None:
    path.write_text(text(found), encoding="utf-8", newline="\n")


def load(path: Path) -> Ledger:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"実験の台帳を読めない: {path}。直し方: ある台帳の JSON のパスを渡す") from error
    return parse(content)
