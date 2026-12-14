from dataclasses import dataclass
from enum import Enum


class Status(Enum):
    ESTABLISHED = "成立"
    NOT_ESTABLISHED = "計測不成立"


@dataclass(frozen=True)
class Finding:
    code: str
    where: str
    detail: str
