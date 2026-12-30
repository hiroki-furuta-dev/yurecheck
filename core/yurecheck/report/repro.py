import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from yurecheck.assets.skeleton import Affine, Bone
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json, MalformedJson
from yurecheck.trace import tags
from yurecheck.trace.canonical import Vector
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace
from yurecheck.trace.tags import Tag

SCHEMA = "yurecheck.repro/1.0.0"
NEEDED = ("dt", "bones/primary", "bones/pos")
KEYS = frozenset(
    {
        "schema",
        "source",
        "source_ticks",
        "start_tick",
        "end_tick",
        "failure",
        "bones",
        "times_s",
        "dt_s",
        "frame_tags",
        "teleport",
        "reset",
        "primary",
        "observed",
        "settings",
    }
)


@dataclass(frozen=True)
class Margins:
    lead_ticks: int = 30
    tail_ticks: int = 15

    def __post_init__(self) -> None:
        if min(self.lead_ticks, self.tail_ticks) < 0:
            raise Rejected(
                f"前後の余裕の刻み {self.lead_ticks}、{self.tail_ticks} に負の数がある。直し方: 0 以上の整数で書く"
            )


@dataclass(frozen=True)
class Failure:
    first_tick: int
    last_tick: int
    bones: tuple[int, ...]
    reason: str


@dataclass(frozen=True)
class Kept:
    index: int
    bone: Bone


@dataclass(frozen=True)
class Record:
    source: str
    bones: tuple[Bone, ...]
    times: tuple[float, ...]
    dt: tuple[float, ...]
    marks: tuple[Tag, ...]
    teleport: tuple[bool, ...]
    reset: tuple[bool, ...]
    primary: Values
    observed: Values
    settings: Mapping[str, Json]

    def __post_init__(self) -> None:
        count, width = len(self.times), len(self.bones)
        if {len(row) for row in (self.dt, self.marks, self.teleport, self.reset)} != {count}:
            raise Rejected("時刻・刻みの長さ・区間の印・瞬間移動・リセットの数が違う。直し方: 全部の刻みの値を渡す")
        if not count or arrays.shape(self.primary) != (count, width, 3, 4):
            raise Rejected(
                f"入力姿勢の形が {arrays.shape(self.primary)} で、{count} 刻み・{width} 本の骨と合わない。"
                "直し方: 刻み・骨の順に、局所の 3×4 の行列を渡す"
            )
        if arrays.shape(self.observed) != (count, width, 3):
            raise Rejected(
                f"骨の位置の形が {arrays.shape(self.observed)} で、{count} 刻み・{width} 本の骨と合わない。"
                "直し方: 刻み・骨の順に、ワールドの位置を渡す"
            )


@dataclass(frozen=True)
class ReproCase:
    source: str
    source_ticks: int
    start_tick: int
    end_tick: int
    failure: Failure
    bones: tuple[Kept, ...]
    times: tuple[float, ...]
    dt: tuple[float, ...]
    marks: tuple[Tag, ...]
    teleport: tuple[bool, ...]
    reset: tuple[bool, ...]
    primary: tuple[tuple[Affine, ...], ...]
    observed: tuple[tuple[Vector | None, ...], ...]
    settings: Mapping[str, Json] = field(default_factory=dict[str, Json])

    def __post_init__(self) -> None:
        failure = self.failure
        if not (0 <= self.start_tick <= failure.first_tick <= failure.last_tick <= self.end_tick < self.source_ticks):
            raise Rejected(
                f"切り出す刻み {self.start_tick}〜{self.end_tick} と壊れた刻み {failure.first_tick}〜{failure.last_tick} が、"
                f"元の {self.source_ticks} 刻みの中で入れ子になっていない。直し方: 壊れた刻みを含む、範囲の中の区間を書く"
            )
        count = self.end_tick - self.start_tick + 1
        rows = (self.times, self.dt, self.marks, self.teleport, self.reset, self.primary, self.observed)
        if {len(row) for row in rows} != {count}:
            raise Rejected(f"刻みごとの値の数が、区間の {count} 刻みと違う。直し方: 区間の全部の刻みの値を書く")
        checked_times(self.times, self.dt)
        checked_bones(self.bones, failure.bones)
        width = len(self.bones)
        if any(len(row) != width for row in (*self.primary, *self.observed)):
            raise Rejected(f"姿勢の骨の数が、残した骨の {width} 本と違う。直し方: 全部の刻みに、残した骨の値を書く")
        matrices = [*(entry.bone.rest_local for entry in self.bones), *itertools.chain.from_iterable(self.primary)]
        if not all(affine_like(found) for found in matrices):
            raise Rejected("骨の局所の姿勢に、有限の 3×4 の行列でない値がある。直し方: 入力姿勢を有限の数で書く")


def checked_times(times: Sequence[float], dt: Sequence[float]) -> None:
    if not all(math.isfinite(value) for value in (*times, *dt)) or min(dt) < 0.0:
        raise Rejected("時刻か刻みの長さに、負か有限でない数がある。直し方: 秒を、有限の数で書く")
    if any(after < before for before, after in itertools.pairwise(times)):
        raise Rejected("時刻が前の刻みより戻っている。直し方: 時刻を、古い順に書く")


def checked_bones(bones: Sequence[Kept], broken: Sequence[int]) -> None:
    seen: set[int] = set()
    for entry in bones:
        if entry.index < 0 or (seen and entry.index <= max(seen)):
            raise Rejected(f"骨の番号 {entry.index} が、小さい順に並んでいない。直し方: 元の番号の順に1回ずつ書く")
        if entry.bone.parent != -1 and entry.bone.parent not in seen:
            raise Rejected(
                f"骨 {entry.bone.name} の親 {entry.bone.parent} が、残した骨に無い。直し方: 根元までの親を全部残す"
            )
        seen.add(entry.index)
    if not broken or not seen.issuperset(broken):
        raise Rejected("壊れた骨の番号が無いか、残した骨に入っていない。直し方: 壊れた部位の骨の番号を1つ以上書く")


def affine_like(found: Affine) -> bool:
    return [len(row) for row in found] == [4, 4, 4] and all(math.isfinite(value) for row in found for value in row)


def lineage(bones: Sequence[Bone], wanted: Sequence[int]) -> tuple[int, ...]:
    kept: set[int] = set()
    for start in wanted:
        if not 0 <= start < len(bones):
            raise Rejected(f"骨の番号 {start} が、骨の数 {len(bones)} の外。直し方: 記録にある骨の番号を書く")
        index = start
        while index >= 0 and index not in kept:
            kept.add(index)
            parent = bones[index].parent
            if parent >= index:
                raise Rejected(f"骨 {bones[index].name} の親が、自分より前に無い。直し方: 親を子より前に並べる")
            index = parent
    return tuple(sorted(kept))


def settled(settings: Mapping[str, Json]) -> Mapping[str, Json]:
    try:
        found = jsonvalue.table(jsonvalue.checked(settings))
    except MalformedJson as error:
        raise Rejected(f"設定を JSON に書けない: {error}") from error
    return {} if found is None else found


def cut(record: Record, failure: Failure, margins: Margins | None = None, drivers: Sequence[int] = ()) -> ReproCase:
    count, room = len(record.times), margins or Margins()
    if not 0 <= failure.first_tick <= failure.last_tick < count:
        raise Rejected(
            f"壊れた刻み {failure.first_tick}〜{failure.last_tick} が、記録の {count} 刻みの外。"
            "直し方: 記録の中の刻みを、始まりから終わりの順に渡す"
        )
    first = max(0, failure.first_tick - room.lead_ticks)
    end = min(count, failure.last_tick + room.tail_ticks + 1)
    kept = lineage(record.bones, (*failure.bones, *drivers))
    if not kept:
        raise Rejected("壊れた骨の番号が無い。直し方: 壊れた部位の骨の番号を1つ以上渡す")
    poses = arrays.numbers(arrays.columns(arrays.rows(record.primary, first, end - first), kept))
    places = arrays.numbers(arrays.columns(arrays.rows(record.observed, first, end - first), kept))
    affines = [tuple(itertools.batched(cells, 4)) for cells in itertools.batched(poses, 12)]
    points = [
        (x, y, z) if all(math.isfinite(value) for value in (x, y, z)) else None
        for x, y, z in itertools.batched(places, 3)
    ]
    return ReproCase(
        record.source,
        count,
        first,
        end - 1,
        failure,
        tuple(Kept(index, record.bones[index]) for index in kept),
        record.times[first:end],
        record.dt[first:end],
        record.marks[first:end],
        record.teleport[first:end],
        record.reset[first:end],
        tuple(itertools.batched(affines, len(kept))),
        tuple(itertools.batched(points, len(kept))),
        settled(record.settings),
    )


def traced(trace: Trace, bones: Sequence[Bone]) -> Record:
    missing = [name for name in NEEDED if name not in trace.arrays]
    if missing:
        raise Rejected(f"軌跡に配列 {', '.join(missing)} が無い。直し方: 受け口の書き出しに足す")
    dt = arrays.numbers(trace.arrays["dt"])
    marks = trace.arrays.get("frame_tags")
    return Record(
        trace.manifest.run_id,
        tuple(bones),
        tuple(itertools.accumulate(dt)),
        dt,
        (Tag.MOVE,) * len(dt) if marks is None else tags.read(marks),
        tuple(row.get("teleport") is True for row in trace.ticks),
        tuple(row.get("reset") is True for row in trace.ticks),
        trace.arrays["bones/primary"],
        trace.arrays["bones/pos"],
        jsonvalue.member(trace.manifest.raw, "config"),
    )


def external(
    source: str,
    bones: Sequence[Bone],
    poses: Sequence[Sequence[Affine]],
    times: Sequence[float],
    settings: Mapping[str, Json],
    observed: Sequence[Sequence[Vector]] | None = None,
    marks: Sequence[Tag] | None = None,
) -> Record:
    count, width = len(times), len(bones)
    if len(poses) != count or any(len(row) != width for row in poses):
        raise Rejected(
            f"入力姿勢が {count} 刻み・{width} 本の骨とそろわない。直し方: 時刻と同じ数の刻みに、全部の骨の姿勢を渡す"
        )
    if not all(affine_like(found) for row in poses for found in row):
        raise Rejected("入力姿勢に、有限の 3×4 の行列でない値がある。直し方: 局所の姿勢を有限の数で渡す")
    if observed is not None and (len(observed) != count or any(len(row) != width for row in observed)):
        raise Rejected("骨の位置の数が、入力姿勢と違う。直し方: 同じ刻みと骨の位置を渡すか、渡さない")
    unseen = (math.nan, math.nan, math.nan)
    places = [[unseen] * width] * count if observed is None else observed
    steps = (0.0, *(after - before for before, after in itertools.pairwise(times)))
    checked_times(times, steps[:count] or (0.0,))
    return Record(
        source,
        tuple(bones),
        tuple(times),
        steps[:count],
        (Tag.MOVE,) * count if marks is None else tuple(marks),
        (False,) * count,
        (False,) * count,
        arrays.of([[[list(line) for line in found] for found in row] for row in poses], "<f8"),
        arrays.of([[list(point) for point in row] for row in places], "<f8"),
        settings,
    )


def as_json(case: ReproCase) -> dict[str, Json]:
    return {
        "schema": SCHEMA,
        "source": case.source,
        "source_ticks": case.source_ticks,
        "start_tick": case.start_tick,
        "end_tick": case.end_tick,
        "failure": {
            "first_tick": case.failure.first_tick,
            "last_tick": case.failure.last_tick,
            "bones": list(case.failure.bones),
            "reason": case.failure.reason,
        },
        "bones": [
            {
                "index": entry.index,
                "name": entry.bone.name,
                "parent": entry.bone.parent,
                "humanoid": entry.bone.humanoid,
                "rest_local": [list(row) for row in entry.bone.rest_local],
            }
            for entry in case.bones
        ],
        "times_s": list(case.times),
        "dt_s": list(case.dt),
        "frame_tags": [int(tag) for tag in case.marks],
        "teleport": list(case.teleport),
        "reset": list(case.reset),
        "primary": [[[list(line) for line in found] for found in row] for row in case.primary],
        "observed": [[None if point is None else list(point) for point in row] for row in case.observed],
        "settings": case.settings,
    }


def text(case: ReproCase) -> str:
    return jsonvalue.canonical(as_json(case))


def floats(found: Mapping[str, Json], key: str) -> tuple[float, ...]:
    return jsonvalue.matrix({key: [found.get(key)]}, key)[0]


def integers(found: Mapping[str, Json], key: str) -> tuple[int, ...]:
    return tuple(jsonvalue.integer({key: item}, key) for item in jsonvalue.sequence(found, key))


def flags(found: Mapping[str, Json], key: str) -> tuple[bool, ...]:
    listed = jsonvalue.sequence(found, key)
    kept = tuple(item for item in listed if isinstance(item, bool))
    if len(kept) != len(listed):
        raise MalformedJson(f"{key} に真偽でない値がある。直し方: true か false で書く")
    return kept


def kept(found: Mapping[str, Json]) -> Kept:
    humanoid = found.get("humanoid")
    return Kept(
        jsonvalue.integer(found, "index"),
        Bone(
            jsonvalue.text(found, "name"),
            jsonvalue.integer(found, "parent"),
            jsonvalue.matrix(found, "rest_local"),
            humanoid if isinstance(humanoid, str) else None,
        ),
    )


def frames(found: Mapping[str, Json]) -> tuple[tuple[Affine, ...], ...]:
    return tuple(
        tuple(
            jsonvalue.matrix({"primary": item}, "primary") for item in jsonvalue.sequence({"primary": row}, "primary")
        )
        for row in jsonvalue.sequence(found, "primary")
    )


def spot(found: Json) -> Vector | None:
    if found is None:
        return None
    x, y, z = jsonvalue.vector({"observed": found}, "observed", (0.0, 0.0, 0.0))
    return (x, y, z)


def places(found: Mapping[str, Json]) -> tuple[tuple[Vector | None, ...], ...]:
    return tuple(
        tuple(spot(item) for item in jsonvalue.sequence({"observed": row}, "observed"))
        for row in jsonvalue.sequence(found, "observed")
    )


def built(raw: Mapping[str, Json]) -> ReproCase:
    if raw.get("schema") != SCHEMA:
        raise Rejected(f"再現の版が対応していない: {raw.get('schema')!r}。直し方: schema に {SCHEMA} を書く")
    if sorted(raw) != sorted(KEYS):
        raise Rejected(
            f"再現の項目が決まりと違う: {', '.join(sorted(set(raw) ^ KEYS))}。直し方: 書き出したままの項目にする"
        )
    failure, marks = jsonvalue.member(raw, "failure"), integers(raw, "frame_tags")
    return ReproCase(
        jsonvalue.text(raw, "source"),
        jsonvalue.integer(raw, "source_ticks"),
        jsonvalue.integer(raw, "start_tick"),
        jsonvalue.integer(raw, "end_tick"),
        Failure(
            jsonvalue.integer(failure, "first_tick"),
            jsonvalue.integer(failure, "last_tick"),
            integers(failure, "bones"),
            jsonvalue.text(failure, "reason"),
        ),
        tuple(kept(entry) for entry in jsonvalue.tables(raw, "bones")),
        floats(raw, "times_s"),
        floats(raw, "dt_s"),
        tags.read(arrays.of([float(mark) for mark in marks], "<i8")),
        flags(raw, "teleport"),
        flags(raw, "reset"),
        frames(raw),
        places(raw),
        jsonvalue.member(raw, "settings"),
    )


def load(source: str) -> ReproCase:
    try:
        raw = jsonvalue.table(jsonvalue.parse(source))
        if raw is None:
            raise Rejected("再現が表でない。直し方: JSON の表({...})で書く")
        return built(raw)
    except (MalformedJson, OverflowError) as error:
        raise Rejected(f"再現の JSON を読めない: {error}") from error


def write(path: Path, case: ReproCase) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text(case), encoding="utf-8")


def read(path: Path) -> ReproCase:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Rejected(f"再現のファイルを読めない: {error}。直し方: 書き出した JSON のファイルを渡す") from error
    return load(source)
