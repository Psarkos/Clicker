"""SQLite transaction operations for player records."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


class UnitOfWork:
    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def player_by_id(self, player_id: int) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
        return dict(row) if row else None

    def player_by_username(self, username: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM players WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone()
        return dict(row) if row else None

    def player_for_session(self, token_hash: bytes, now: float) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT players.* FROM sessions
            JOIN players ON players.id = sessions.player_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()
        return dict(row) if row else None

    def create_player(
        self, username: str, salt: bytes, password_hash: bytes, now: float
    ) -> int:
        cursor = self._connection.execute(
            """
            INSERT INTO players(username, password_salt, password_hash, last_update)
            VALUES (?, ?, ?, ?)
            """,
            (username, salt, password_hash, now),
        )
        return cursor.lastrowid

    def create_session(self, token_hash: bytes, player_id: int, expires_at: float) -> None:
        self._connection.execute(
            "INSERT INTO sessions(token_hash, player_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, player_id, expires_at),
        )

    def delete_session(self, token_hash: bytes) -> None:
        self._connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def consume_auth_attempt(self, address: str, now: float, limit: int) -> bool:
        window = int(now // 60)
        row = self._connection.execute(
            "SELECT window_start, attempts FROM auth_attempts WHERE address = ?", (address,)
        ).fetchone()
        attempts = row["attempts"] if row and row["window_start"] == window else 0
        if attempts >= limit:
            return False
        self._connection.execute(
            """
            INSERT INTO auth_attempts(address, window_start, attempts) VALUES (?, ?, 1)
            ON CONFLICT(address) DO UPDATE SET window_start = excluded.window_start,
            attempts = CASE WHEN auth_attempts.window_start = excluded.window_start
              THEN auth_attempts.attempts + 1 ELSE 1 END
            """,
            (address, window),
        )
        return True

    def settle_player(self, player_id: int, bonus: float, now: float) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE players
            SET credits = credits + ?, total_energy_supplied = total_energy_supplied + ?,
            last_update = ?, revision = revision + 1
            WHERE id = ?
            """,
            (bonus, bonus, now, player_id),
        )
        player = self.player_by_id(player_id)
        if player is None:
            raise RuntimeError("Player disappeared while settling production.")
        return player

    def record_intervention(
        self,
        player_id: int,
        credits: float,
        energy_supplied: float,
        bucket: int,
        interventions_in_bucket: int,
    ) -> None:
        self._connection.execute(
            """
            UPDATE players SET credits = ?, total_energy_supplied = total_energy_supplied + ?,
            interventions = interventions + 1, intervention_bucket = ?,
            interventions_in_bucket = ?, revision = revision + 1 WHERE id = ?
            """,
            (credits, energy_supplied, bucket, interventions_in_bucket, player_id),
        )

    def save_deployment(
        self, player_id: int, credits: float, installations: dict[str, int]
    ) -> None:
        self._connection.execute(
            """
            UPDATE players SET credits = ?, installations_json = ?, revision = revision + 1
            WHERE id = ?
            """,
            (credits, json.dumps(installations, separators=(",", ":")), player_id),
        )

    def update_asteroid(
        self,
        player_id: int,
        asteroid_id: str | None,
        started_at: float | None,
        expires_at: float | None,
        next_spawn_at: float | None,
    ) -> None:
        self._connection.execute(
            """
            UPDATE players SET asteroid_id = ?, asteroid_started_at = ?,
            asteroid_expires_at = ?, asteroid_ready_at = ? WHERE id = ?
            """,
            (asteroid_id, started_at, expires_at, next_spawn_at, player_id),
        )

    def save_technology(
        self, player_id: int, technologies: list[str], next_spawn_at: float
    ) -> None:
        self._connection.execute(
            """
            UPDATE players SET technologies_json = ?, asteroid_id = NULL,
            asteroid_started_at = NULL, asteroid_expires_at = NULL,
            asteroid_ready_at = ?, revision = revision + 1 WHERE id = ?
            """,
            (json.dumps(technologies, separators=(",", ":")), next_spawn_at, player_id),
        )

    def reset_player(self, player_id: int, now: float, next_spawn_at: float) -> None:
        self._connection.execute(
            """
            UPDATE players SET credits = 0, total_energy_supplied = 0, interventions = 0,
            installations_json = '{}', technologies_json = '[]', asteroid_ready_at = ?, asteroid_id = NULL,
            asteroid_started_at = NULL, asteroid_expires_at = NULL,
            intervention_bucket = 0, interventions_in_bucket = 0, last_update = ?,
            revision = revision + 1
            WHERE id = ?
            """,
            (next_spawn_at, now, player_id),
        )
