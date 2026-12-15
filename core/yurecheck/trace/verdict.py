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


class Outcome(Enum):
    PASS = "合格"
    FAIL = "不合格"
    NOT_APPLICABLE = "適用外"
    NOT_OBSERVED = "未観測"


@dataclass(frozen=True)
class Judgment:
    name: str
    outcome: Outcome
    detail: str
