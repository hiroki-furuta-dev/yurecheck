import hashlib
import math
import random
import struct
from collections.abc import Mapping, Sequence

from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import scene
from yurecheck.trace import layout, npy, store, summary
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Recording

FORMAT = "yurecheck.vectors/1.0.0"
FRAMES = 3
FPS = 60
SEED = 20261223
RANDOM_NUMBERS = 200
UNEVEN_POWERS = (-1017, -1007, -957, -549, -383, -296, -140, -44, -24, 89, 122, 976)
EDGES = (
    0.0,
    -0.0,
    1.0,
    -1.5,
    0.1,
    1.0 / 60.0,
    100.0,
    123456789.125,
    0.001,
    0.0001,
    0.00012345,
    0.00001,
    -0.000099999,
    999999999999999.9,
    1e15,
    9999999999999998.0,
    1e16,
    12345678901234567890.0,
    1e22,
    1e23,
    9007199254740993.0,
    5e-324,
    2.225073858507201e-308,
    2.2250738585072014e-308,
    1.7976931348623157e308,
)
TEXTS = (
    "",
    "ASCII only",
    "髪の揺れ",
    'quote " backslash \\ slash /',
    "\b\t\n\f\r",
    "\x00\x01\x1f\x7f\x80",
    "\u2028\u2029",
    "\U0001f600",
)
NESTED: tuple[Json, ...] = (
    None,
    True,
    False,
    0,
    -(2**63),
    2**63 - 1,
    [],
    {},
    [[], {}, [None]],
    {"b": 1, "a": {"d": [1, 2.0], "c": None}, "B": True, "": "empty key"},
    {"\U0001f600": 1, "\uff5e": 2, "z": 3, "\u00e9": 4, "\n": 5},
)


def hexed(data: bytes) -> str:
    return f"x{data.hex()}"


def words(value: Json) -> list[str]:
    if isinstance(value, Mapping):
        inner = [word for key, item in value.items() for word in (f"key {hexed(key.encode('utf-8'))}", *words(item))]
        return ["table", *inner, "end"]
    if isinstance(value, str):
        return [f"text {hexed(value.encode('utf-8'))}"]
    if isinstance(value, Sequence):
        return ["list", *(word for item in value for word in words(item)), "end"]
    if value is None or isinstance(value, bool):
        return [jsonvalue.canonical(value).strip()]
    return [f"number {value.hex()}" if isinstance(value, float) else f"integer {value}"]


def json_text(values: Sequence[Json]) -> str:
    lines = [FORMAT, "kind json"]
    for value in values:
        lines.extend(
            (
                "case",
                *words(value),
                f"expect {hexed(jsonvalue.canonical(value).encode('utf-8'))}",
            )
        )
    return "\n".join(lines) + "\n"


def drawn() -> list[float]:
    source = random.Random(SEED)
    found = [struct.unpack("<d", source.randbytes(8))[0] for _ in range(RANDOM_NUMBERS)]
    return [value for value in found if math.isfinite(value)]


def number_values() -> list[float]:
    return [*EDGES, *(math.ldexp(1.0, power) for power in UNEVEN_POWERS), *drawn()]


def digest_text() -> str:
    lines = [FORMAT, "kind sha256"]
    for size in (0, 1, 3, 55, 56, 63, 64, 65, 119, 120, 1000):
        data = bytes(index * 7 % 256 for index in range(size))
        lines.extend((f"data {hexed(data)}", f"expect {hashlib.sha256(data).hexdigest()}"))
    return "\n".join(lines) + "\n"


def bits(name: str, values: Values) -> list[str]:
    found = layout.of(name)
    if found is None:
        raise Rejected(f"決まった名前の配列でない: {name}。直し方: 配列の名前を、形式の決まりの名前にする")
    width = npy.ITEM_BYTES[found.descr]
    block = arrays.block(values, found.descr)
    sizes = " ".join(str(size) for size in block.shape)
    items = [block.data[start : start + width][::-1].hex() for start in range(0, len(block.data), width)]
    return [f"array {name} {found.descr} {sizes}", " ".join(("bits", *items))]


def trace_text(recording: Recording) -> str:
    lines = [FORMAT, "kind trace", "header", *words(recording.header)]
    for name, values in recording.arrays.items():
        lines.extend(bits(name, values))
    for row in recording.ticks:
        lines.extend(("tick", *words(row)))
    for row in recording.events:
        lines.extend(("event", *words(row)))
    lines.extend(("summary", *words(recording.summary)))
    lines.extend(f"expect {name} {hexed(data)}" for name, data in sorted(store.files(recording).items()))
    return "\n".join(lines) + "\n"


def broken() -> Recording:
    whole = scene.recording("unreal", FRAMES, FPS, teleport_tick=1)
    rows = arrays.floats(whole.arrays["bones/pos"])
    rows[1, 0, 0] = math.nan
    rows[1, 1, 1] = -math.nan
    rows[2, 0, 2] = math.inf
    rows[2, 1, 0] = -math.inf
    loaded = {**whole.arrays, "bones/pos": rows.astype("<f4")}
    events: list[Mapping[str, Json]] = [{"tick": 1, "kind": "teleport", "note": "瞬間移動\n"}]
    return Recording(whole.header, loaded, whole.ticks, events, summary.count(loaded, whole.ticks))


def texts() -> Mapping[str, str]:
    return {
        "json_nested": json_text((*TEXTS, *NESTED)),
        "json_numbers": json_text(number_values()),
        "sha256": digest_text(),
        "trace_unity": trace_text(scene.recording("unity", FRAMES, FPS)),
        "trace_unreal": trace_text(broken()),
    }
