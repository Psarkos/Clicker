from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AuthResult:
    username: str
    state: dict[str, Any]
    token: str
