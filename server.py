#!/usr/bin/env python3
"""Authoritative game server and account storage for Petite fabrique d’étoiles."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("CLICKER_DATABASE", ROOT / "clicker.sqlite3"))
SESSION_SECONDS = 30 * 24 * 60 * 60
OFFLINE_CAP_SECONDS = 8 * 60 * 60
MAX_CLICKS_PER_SECOND = 12
PASSWORD_ITERATIONS = 310_000
COOKIE_SECURE = os.environ.get("CLICKER_COOKIE_SECURE") == "1"
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
UPGRADES = json.loads((ROOT / "upgrades.json").read_text(encoding="utf-8"))
UPGRADES_BY_ID = {upgrade["id"]: upgrade for upgrade in UPGRADES}


def validate_upgrade_config() -> None:
    if not UPGRADES or len(UPGRADES_BY_ID) != len(UPGRADES):
        raise RuntimeError("upgrades.json must contain upgrades with unique ids")
    for upgrade in UPGRADES:
        if (
            not isinstance(upgrade.get("baseCost"), (int, float))
            or upgrade["baseCost"] <= 0
            or not isinstance(upgrade.get("click"), (int, float))
            or not isinstance(upgrade.get("rate"), (int, float))
        ):
            raise RuntimeError(f"Invalid upgrade configuration: {upgrade.get('id')}")


validate_upgrade_config()


@contextmanager
def connect_database() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DATABASE, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with connect_database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS players (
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
        DATABASE.chmod(0o600)


def check_auth_rate(connection: sqlite3.Connection, address: str, now: float) -> None:
    window = int(now // 60)
    row = connection.execute(
        "SELECT window_start, attempts FROM auth_attempts WHERE address = ?", (address,)
    ).fetchone()
    attempts = row["attempts"] if row and row["window_start"] == window else 0
    if attempts >= 20:
        raise APIError(HTTPStatus.TOO_MANY_REQUESTS, "Trop de tentatives. Réessaie dans une minute.")
    connection.execute(
        """
        INSERT INTO auth_attempts(address, window_start, attempts) VALUES (?, ?, 1)
        ON CONFLICT(address) DO UPDATE SET window_start = excluded.window_start,
        attempts = CASE WHEN auth_attempts.window_start = excluded.window_start
          THEN auth_attempts.attempts + 1 ELSE 1 END
        """,
        (address, window),
    )


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def owned_from_row(row: sqlite3.Row) -> dict[str, int]:
    try:
        stored = json.loads(row["owned_json"])
    except (TypeError, json.JSONDecodeError):
        stored = {}
    return {
        upgrade["id"]: max(0, int(stored.get(upgrade["id"], 0)))
        for upgrade in UPGRADES
    }


def production_for(owned: dict[str, int]) -> float:
    return sum(upgrade["rate"] * owned[upgrade["id"]] for upgrade in UPGRADES)


def click_power_for(owned: dict[str, int]) -> float:
    return 1 + sum(upgrade["click"] * owned[upgrade["id"]] for upgrade in UPGRADES)


def cost_for(upgrade: dict, owned_count: int) -> int:
    return math.floor(upgrade["baseCost"] * 1.17**owned_count)


def is_unlocked(upgrade_id: str, owned: dict[str, int]) -> bool:
    index = next(
        (index for index, upgrade in enumerate(UPGRADES) if upgrade["id"] == upgrade_id),
        None,
    )
    if index is None:
        return False
    if index == 0:
        return True
    upgrade = UPGRADES[index]
    required = upgrade.get("unlockAfterPrevious", 10)
    return owned[UPGRADES[index - 1]["id"]] >= required


def settle_player(connection: sqlite3.Connection, row: sqlite3.Row, now: float) -> sqlite3.Row:
    owned = owned_from_row(row)
    elapsed = min(OFFLINE_CAP_SECONDS, max(0, now - row["last_update"]))
    bonus = production_for(owned) * elapsed
    connection.execute(
        """
        UPDATE players
        SET dust = dust + ?, lifetime = lifetime + ?, last_update = ?, revision = revision + 1
        WHERE id = ?
        """,
        (bonus, bonus, now, row["id"]),
    )
    return connection.execute("SELECT * FROM players WHERE id = ?", (row["id"],)).fetchone()


def public_state(row: sqlite3.Row) -> dict:
    owned = owned_from_row(row)
    return {
        "dust": row["dust"],
        "lifetime": row["lifetime"],
        "clicks": row["clicks"],
        "owned": owned,
        "rate": production_for(owned),
        "clickPower": click_power_for(owned),
        "unlocked": [upgrade["id"] for upgrade in UPGRADES if is_unlocked(upgrade["id"], owned)],
        "revision": row["revision"],
    }


class APIError(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status


class ClickerHandler(BaseHTTPRequestHandler):
    server_version = "StarClicker/1.0"

    def log_message(self, format_string: str, *args) -> None:
        print(f"{self.address_string()} - {format_string % args}")

    def send_json(self, status: HTTPStatus, payload: dict, cookie: str | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, error: APIError) -> None:
        self.send_json(error.status, {"error": str(error)})

    def read_json(self) -> dict:
        length = self.headers.get("Content-Length")
        if not length or not length.isdecimal() or int(length) > 4096:
            raise APIError(HTTPStatus.BAD_REQUEST, "Requête invalide.")
        try:
            payload = json.loads(self.rfile.read(int(length)))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise APIError(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.") from None
        if not isinstance(payload, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "Objet JSON attendu.")
        return payload

    def verify_origin(self) -> None:
        origin = self.headers.get("Origin")
        parsed = urlsplit(origin or "")
        host = self.headers.get("Host", "")
        if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != host.lower():
            raise APIError(HTTPStatus.FORBIDDEN, "Origine de requête refusée.")

    def session_player(self, connection: sqlite3.Connection) -> sqlite3.Row:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            raise APIError(HTTPStatus.UNAUTHORIZED, "Connecte-toi pour continuer.") from None
        morsel = cookie.get("session")
        if not morsel:
            raise APIError(HTTPStatus.UNAUTHORIZED, "Connecte-toi pour continuer.")
        token = morsel.value
        if not re.fullmatch(r"[A-Za-z0-9_-]{40,64}", token):
            raise APIError(HTTPStatus.UNAUTHORIZED, "Session invalide.")
        session = connection.execute(
            "SELECT player_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (hash_token(token), time.time()),
        ).fetchone()
        if not session:
            raise APIError(HTTPStatus.UNAUTHORIZED, "Session expirée. Reconnecte-toi.")
        player = connection.execute("SELECT * FROM players WHERE id = ?", (session["player_id"],)).fetchone()
        if not player:
            raise APIError(HTTPStatus.UNAUTHORIZED, "Session invalide.")
        return player

    def cookie_value(self, token: str, max_age: int) -> str:
        parts = [
            f"session={token}",
            "Path=/",
            "HttpOnly",
            "SameSite=Strict",
            f"Max-Age={max_age}",
        ]
        if COOKIE_SECURE:
            parts.append("Secure")
        return "; ".join(parts)

    def create_session(self, connection: sqlite3.Connection, player_id: int) -> str:
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO sessions(token_hash, player_id, expires_at) VALUES (?, ?, ?)",
            (hash_token(token), player_id, time.time() + SESSION_SECONDS),
        )
        return token

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            self.send_static("index.html", "text/html; charset=utf-8")
            return
        if path == "/upgrades.json":
            self.send_static("upgrades.json", "application/json; charset=utf-8")
            return
        if path == "/api/config":
            self.send_json(HTTPStatus.OK, {"upgrades": UPGRADES})
            return
        if path != "/api/state":
            self.send_error_json(APIError(HTTPStatus.NOT_FOUND, "Route introuvable."))
            return
        try:
            with connect_database() as connection:
                player = self.session_player(connection)
                now = time.time()
                with connection:
                    player = settle_player(connection, player, now)
                self.send_json(
                    HTTPStatus.OK,
                    {"username": player["username"], "state": public_state(player)},
                )
        except APIError as error:
            self.send_error_json(error)
        except sqlite3.Error:
            self.send_error_json(APIError(HTTPStatus.INTERNAL_SERVER_ERROR, "Erreur de stockage."))

    def send_static(self, filename: str, content_type: str) -> None:
        try:
            body = (ROOT / filename).read_bytes()
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        try:
            self.verify_origin()
            payload = self.read_json()
            path = urlsplit(self.path).path
            if path in ("/api/register", "/api/login"):
                self.handle_auth(path, payload)
            elif path == "/api/logout":
                self.handle_logout()
            elif path in ("/api/click", "/api/buy", "/api/reset"):
                self.handle_game_action(path, payload)
            else:
                raise APIError(HTTPStatus.NOT_FOUND, "Route introuvable.")
        except APIError as error:
            self.send_error_json(error)
        except sqlite3.IntegrityError:
            self.send_error_json(APIError(HTTPStatus.CONFLICT, "Ce nom de joueur est déjà utilisé."))
        except sqlite3.Error:
            self.send_error_json(APIError(HTTPStatus.INTERNAL_SERVER_ERROR, "Erreur de stockage."))

    def handle_auth(self, path: str, payload: dict) -> None:
        username = payload.get("username")
        password = payload.get("password")
        if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username):
            raise APIError(
                HTTPStatus.BAD_REQUEST,
                "Le nom doit contenir de 3 à 32 lettres, chiffres, tirets ou soulignés.",
            )
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise APIError(HTTPStatus.BAD_REQUEST, "Le mot de passe doit contenir de 10 à 128 caractères.")

        with connect_database() as connection:
            check_auth_rate(connection, self.client_address[0], time.time())

        with connect_database() as connection:
            with connection:
                if path == "/api/register":
                    salt = secrets.token_bytes(16)
                    password_hash = hashlib.pbkdf2_hmac(
                        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
                    )
                    cursor = connection.execute(
                        """
                        INSERT INTO players(username, password_salt, password_hash, last_update)
                        VALUES (?, ?, ?, ?)
                        """,
                        (username, salt, password_hash, time.time()),
                    )
                    player_id = cursor.lastrowid
                else:
                    player = connection.execute(
                        "SELECT * FROM players WHERE username = ? COLLATE NOCASE", (username,)
                    ).fetchone()
                    candidate = (
                        hashlib.pbkdf2_hmac(
                            "sha256", password.encode("utf-8"), player["password_salt"], PASSWORD_ITERATIONS
                        )
                        if player
                        else b"\0" * 32
                    )
                    if not player or not hmac.compare_digest(candidate, player["password_hash"]):
                        raise APIError(HTTPStatus.UNAUTHORIZED, "Nom de joueur ou mot de passe incorrect.")
                    player_id = player["id"]
                token = self.create_session(connection, player_id)
                player = connection.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()

        self.send_json(
            HTTPStatus.OK,
            {"username": player["username"], "state": public_state(player)},
            self.cookie_value(token, SESSION_SECONDS),
        )

    def handle_logout(self) -> None:
        with connect_database() as connection:
            with connection:
                player = self.session_player(connection)
                cookie = SimpleCookie()
                cookie.load(self.headers.get("Cookie", ""))
                connection.execute(
                    "DELETE FROM sessions WHERE token_hash = ?",
                    (hash_token(cookie["session"].value),),
                )
        self.send_json(
            HTTPStatus.OK,
            {"ok": True},
            self.cookie_value("", 0),
        )

    def handle_game_action(self, path: str, payload: dict) -> None:
        with connect_database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            player = self.session_player(connection)
            now = time.time()
            player = settle_player(connection, player, now)
            owned = owned_from_row(player)
            dust = player["dust"]

            if path == "/api/click":
                bucket = int(now)
                clicks_in_bucket = player["clicks_in_bucket"] if player["click_bucket"] == bucket else 0
                if clicks_in_bucket >= MAX_CLICKS_PER_SECOND:
                    connection.rollback()
                    raise APIError(HTTPStatus.TOO_MANY_REQUESTS, "Trop de clics. Réessaie dans un instant.")
                dust += click_power_for(owned)
                connection.execute(
                    """
                    UPDATE players SET dust = ?, lifetime = lifetime + ?, clicks = clicks + 1,
                    click_bucket = ?, clicks_in_bucket = ?, revision = revision + 1 WHERE id = ?
                    """,
                    (dust, click_power_for(owned), bucket, clicks_in_bucket + 1, player["id"]),
                )
            elif path == "/api/buy":
                upgrade_id = payload.get("upgradeId")
                upgrade = UPGRADES_BY_ID.get(upgrade_id) if isinstance(upgrade_id, str) else None
                if not upgrade:
                    connection.rollback()
                    raise APIError(HTTPStatus.BAD_REQUEST, "Amélioration inconnue.")
                if not is_unlocked(upgrade_id, owned):
                    connection.rollback()
                    raise APIError(HTTPStatus.FORBIDDEN, "Cette amélioration est encore verrouillée.")
                cost = cost_for(upgrade, owned[upgrade_id])
                if dust < cost:
                    connection.rollback()
                    raise APIError(HTTPStatus.CONFLICT, "Tu n’as pas assez de poussière stellaire.")
                owned[upgrade_id] += 1
                connection.execute(
                    """
                    UPDATE players SET dust = ?, owned_json = ?, revision = revision + 1 WHERE id = ?
                    """,
                    (dust - cost, json.dumps(owned, separators=(",", ":")), player["id"]),
                )
            else:
                connection.execute(
                    """
                    UPDATE players SET dust = 0, lifetime = 0, clicks = 0, owned_json = '{}',
                    click_bucket = 0, clicks_in_bucket = 0, last_update = ?, revision = revision + 1
                    WHERE id = ?
                    """,
                    (now, player["id"]),
                )

            connection.commit()
            player = connection.execute("SELECT * FROM players WHERE id = ?", (player["id"],)).fetchone()
        self.send_json(HTTPStatus.OK, {"state": public_state(player)})

    def do_OPTIONS(self) -> None:
        self.send_error_json(APIError(HTTPStatus.METHOD_NOT_ALLOWED, "Méthode non autorisée."))


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Lance le serveur de Petite fabrique d’étoiles.")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d’écoute (défaut : 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port HTTP (défaut : 8000)")
    args = parser.parse_args()
    initialize_database()
    server = ThreadingHTTPServer((args.host, args.port), ClickerHandler)
    print(f"Jeu disponible sur http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
