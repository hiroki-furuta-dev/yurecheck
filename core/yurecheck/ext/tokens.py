import struct
from collections.abc import Mapping, Sequence

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json


def hexed(data: bytes) -> str:
    return f"x{data.hex()}"


def named(text: str) -> str:
    return hexed(text.encode("utf-8"))


def bits(value: float) -> str:
    return struct.pack(">d", value).hex()


def words(value: Json) -> list[str]:
    if isinstance(value, Mapping):
        inner = [word for key, item in value.items() for word in (f"key {named(key)}", *words(item))]
        return ["table", *inner, "end"]
    if isinstance(value, str):
        return [f"text {named(value)}"]
    if isinstance(value, Sequence):
        return ["list", *(word for item in value for word in words(item)), "end"]
    if value is None or isinstance(value, bool):
        return [jsonvalue.canonical(value).strip()]
    return [f"number {value.hex()}" if isinstance(value, float) else f"integer {value}"]


def bit_words(value: Json) -> list[str]:
    return [
        f"double {bits(float.fromhex(word.removeprefix('number ')))}" if word.startswith("number ") else word
        for word in words(value)
    ]
