from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from backend.storage.player_unit_of_work import PlayerUnitOfWork


class Database(Protocol):
    def transaction(
        self, *, immediate: bool = False
    ) -> AbstractContextManager[PlayerUnitOfWork]: ...
