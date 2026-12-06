from __future__ import annotations

from typing import Any, Protocol


class PlayerUnitOfWork(Protocol):
    def player_by_id(self, player_id: int) -> dict[str, Any] | None: ...

    def player_by_username(self, username: str) -> dict[str, Any] | None: ...

    def player_for_session(self, token_hash: bytes, now: float) -> dict[str, Any] | None: ...

    def create_player(self, username: str, salt: bytes, password_hash: bytes, now: float) -> int: ...

    def create_session(self, token_hash: bytes, player_id: int, expires_at: float) -> None: ...

    def delete_session(self, token_hash: bytes) -> None: ...

    def consume_auth_attempt(self, address: str, now: float, limit: int) -> bool: ...

    def settle_player(self, player_id: int, bonus: float, now: float) -> dict[str, Any]: ...

    def record_intervention(
        self,
        player_id: int,
        credits: float,
        energy_supplied: float,
        bucket: int,
        interventions_in_bucket: int,
    ) -> None: ...

    def save_deployment(
        self, player_id: int, credits: float, installations: dict[str, int]
    ) -> None: ...

    def update_asteroid(
        self,
        player_id: int,
        asteroid_id: str | None,
        started_at: float | None,
        expires_at: float | None,
        next_spawn_at: float | None,
    ) -> None: ...

    def save_technology(
        self, player_id: int, technologies: list[str], next_spawn_at: float
    ) -> None: ...

    def reset_player(self, player_id: int, now: float, next_spawn_at: float) -> None: ...
