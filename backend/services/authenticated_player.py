from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AuthenticatedPlayer:
    username: str
    state: dict[str, Any]
