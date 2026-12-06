import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from backend.storage.sqlite_database import SQLiteDatabase


class SQLiteMigrationTests(unittest.TestCase):
    def test_legacy_schema_is_reset_for_the_energy_domain(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute(
                """
                CREATE TABLE players (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    dust REAL NOT NULL DEFAULT 0,
                    lifetime REAL NOT NULL DEFAULT 0,
                    clicks INTEGER NOT NULL DEFAULT 0,
                    owned_json TEXT NOT NULL DEFAULT '{}',
                    last_update REAL NOT NULL,
                    click_bucket INTEGER NOT NULL DEFAULT 0,
                    clicks_in_bucket INTEGER NOT NULL DEFAULT 0,
                    revision INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                "INSERT INTO players(username, password_salt, password_hash, dust, last_update) "
                "VALUES (?, ?, ?, ?, ?)",
                ("Alice", b"salt", b"hash", 42, time.time()),
            )
            connection.commit()
            connection.close()

            database = SQLiteDatabase(path)
            database.initialize()
            with database.transaction() as unit:
                player = unit.player_by_username("Alice")

            self.assertIsNone(player)
            connection = database.connect()
            try:
                columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(players)").fetchall()
                }
            finally:
                connection.close()

            self.assertTrue({
                "credits",
                "total_energy_supplied",
                "interventions",
                "installations_json",
                "technologies_json",
            } <= columns)
            self.assertFalse({"dust", "owned_json", "artifacts_json"} & columns)


if __name__ == "__main__":
    unittest.main()
