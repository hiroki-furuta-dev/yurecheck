import operator
from collections.abc import Iterable, Mapping
from typing import TypeGuard

import jsonschema

from yurecheck.ext.jsonvalue import Json


def is_iterable(value: object) -> TypeGuard[Iterable[object]]:
    return isinstance(value, Iterable)


def violations(schema: Mapping[str, Json], instance: Json) -> tuple[str, ...]:
    validator = jsonschema.Draft202012Validator(schema)
    errors: object = operator.methodcaller("iter_errors", instance)(validator)
    found: list[str] = []
    for error in errors if is_iterable(errors) else ():
        where: object = getattr(error, "json_path", "$")
        message: object = getattr(error, "message", "")
        found.append(f"{where}: {message}")
    return tuple(sorted(found))
