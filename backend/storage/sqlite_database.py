"""SQLite database transaction and schema management."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.storage.unit_of_work import UnitOfWork


class SQLiteDatabase:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def transaction(self, *, immediate: bool = False) -> Iterator[UnitOfWork]:
        connection = self.connect()
        try:
            if immediate:
                connection.execute("BEGIN IMMEDIATE")
            yield UnitOfWork(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self.connect()
        try:
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            if "players" in tables:
                player_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(players)").fetchall()
                }
                required_columns = {
                    "id",
                    "username",
                    "password_salt",
                    "password_hash",
                    "credits",
                    "total_energy_supplied",
                    "interventions",
                    "installations_json",
                    "technologies_json",
                    "asteroid_ready_at",
                    "asteroid_id",
                    "asteroid_started_at",
                    "asteroid_expires_at",
                    "last_update",
                    "intervention_bucket",
                    "interventions_in_bucket",
                    "revision",
                }
                if not required_columns.issubset(player_columns):
                    connection.execute("DROP TABLE IF EXISTS sessions")
                    connection.execute("DROP TABLE IF EXISTS players")
                    connection.execute("DROP TABLE IF EXISTS auth_attempts")
                    print(
                        "Ancien schéma détecté : les comptes et progressions ont été "
                        "réinitialisés pour AstreVive Énergies."
                    )

            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS players (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    credits REAL NOT NULL DEFAULT 0,
                    total_energy_supplied REAL NOT NULL DEFAULT 0,
                    interventions INTEGER NOT NULL DEFAULT 0,
                    installations_json TEXT NOT NULL DEFAULT '{}',
                    technologies_json TEXT NOT NULL DEFAULT '[]',
                    asteroid_ready_at REAL,
                    asteroid_id TEXT,
                    asteroid_started_at REAL,
                    asteroid_expires_at REAL,
                    last_update REAL NOT NULL,
                    intervention_bucket INTEGER NOT NULL DEFAULT 0,
                    interventions_in_bucket INTEGER NOT NULL DEFAULT 0,
                    revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash BLOB PRIMARY KEY,
                    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
                CREATE TABLE IF NOT EXISTS auth_attempts (
                    address TEXT PRIMARY KEY,
                    window_start INTEGER NOT NULL,
                    attempts INTEGER NOT NULL
                );
                """
            )
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
            connection.execute(
                "DELETE FROM auth_attempts WHERE window_start < ?",
                (int(time.time() // 60),),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        self.path.chmod(0o600)
