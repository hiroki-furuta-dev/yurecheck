import json
import math
from collections.abc import Mapping, Sequence
from typing import TypeGuard

type Json = str | int | float | bool | Mapping[str, Json] | Sequence[Json] | None


class MalformedJson(ValueError):
    pass


def is_table(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise MalformedJson(f"同じキーが2回ある: {', '.join(repeated)}。直し方: キーを1回だけ書く")
    return dict(pairs)


def refuse_constant(name: str) -> float:
    raise MalformedJson(f"JSON に無い値がある: {name}。直し方: NaN と無限大は JSON に書かず、診断の配列に残す")


def checked(value: object, where: str = "$") -> Json:
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise MalformedJson(f"{where} が有限の数でない。直し方: NaN と無限大は JSON に書かず、診断の配列に残す")
        return value
    if is_table(value):
        found: dict[str, Json] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise MalformedJson(f"{where} のキーが文字列でない: {key!r}。直し方: キーを文字列で書く")
            found[key] = checked(item, f"{where}.{key}")
        return found
    if is_list(value):
        return [checked(item, f"{where}[{index}]") for index, item in enumerate(value)]
    raise MalformedJson(
        f"{where} が JSON の値でない: {type(value).__name__}。直し方: 文字列・数・真偽・null・配列・表で書く"
    )


def parse(text: str) -> Json:
    try:
        value: object = json.loads(text, object_pairs_hook=unique_pairs, parse_constant=refuse_constant)
    except json.JSONDecodeError as error:
        raise MalformedJson(f"JSON として読めない: {error}。直し方: 示された位置の書き方を直す") from error
    return checked(value)


def table(value: Json) -> Mapping[str, Json] | None:
    return value if isinstance(value, Mapping) else None


def items(value: Json) -> Sequence[Json] | None:
    return value if isinstance(value, Sequence) and not isinstance(value, str) else None


def canonical(value: Json) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def member(found: Mapping[str, Json], key: str) -> Mapping[str, Json]:
    value = table(found.get(key))
    if value is None:
        raise MalformedJson(f"{key} が表でない。直し方: {key} を表({{...}})で書く")
    return value


def sequence(found: Mapping[str, Json], key: str) -> Sequence[Json]:
    value = items(found.get(key))
    if value is None:
        raise MalformedJson(f"{key} が配列でない。直し方: {key} を配列([...])で書く")
    return value


def text(found: Mapping[str, Json], key: str) -> str:
    value = found.get(key)
    if not isinstance(value, str):
        raise MalformedJson(f"{key} が文字列でない。直し方: {key} を文字列で書く")
    return value


def integer(found: Mapping[str, Json], key: str) -> int:
    value = found.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise MalformedJson(f"{key} が整数でない。直し方: {key} を整数で書く")
    return value


def matrix(found: Mapping[str, Json], key: str) -> tuple[tuple[float, ...], ...]:
    rows: list[tuple[float, ...]] = []
    for row in sequence(found, key):
        cells = items(row)
        if cells is None or any(isinstance(cell, bool) or not isinstance(cell, int | float) for cell in cells):
            raise MalformedJson(f"{key} が数の行列でない。直し方: {key} を、数の配列の配列で書く")
        rows.append(tuple(float(cell) for cell in cells if isinstance(cell, int | float)))
    return tuple(rows)


def tables(found: Mapping[str, Json], key: str) -> tuple[Mapping[str, Json], ...]:
    rows = tuple(table(item) for item in sequence(found, key)) if key in found else ()
    kept = tuple(row for row in rows if row is not None)
    if len(kept) != len(rows):
        raise MalformedJson(f"{key} に表でない要素がある。直し方: {key} の要素を全部、表({{...}})で書く")
    return kept


def vector(found: Mapping[str, Json], key: str, default: tuple[float, ...]) -> tuple[float, ...]:
    cells = sequence(found, key) if key in found else default
    kept = tuple(float(cell) for cell in cells if isinstance(cell, int | float) and not isinstance(cell, bool))
    if len(cells) != len(default) or len(kept) != len(default):
        raise MalformedJson(f"{key} が {len(default)} 個の数でない。直し方: {key} を、数 {len(default)} 個の配列で書く")
    return kept


def number(found: Mapping[str, Json], key: str, default: float) -> float:
    return vector({key: [found[key]]} if key in found else {}, key, (default,))[0]
