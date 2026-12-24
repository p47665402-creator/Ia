from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Token:
    type: str
    value: Any
    line: int
    column: int
