"""Account registration, authentication, and session management."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from http import HTTPStatus
from typing import Any

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog
from backend.services.auth_result import AuthResult
from backend.services.authentication import hash_token, player_for_session, session_token_hash
from backend.services.public_game_state import public_game_state
from backend.services.service_error import ServiceError
from backend.services.settings import (
    MAX_AUTH_ATTEMPTS_PER_MINUTE,
    PASSWORD_ITERATIONS,
    SESSION_SECONDS,
)
from backend.storage.database import Database


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")


class AccountService:
    def __init__(
        self,
        database: Database,
        installations: InstallationCatalog,
        technologies: TechnologyCatalog,
        *,
        clock=time.time,
        password_iterations: int = PASSWORD_ITERATIONS,
    ):
        self._database = database
        self._installations = installations
        self._technologies = technologies
        self._clock = clock
        self._password_iterations = password_iterations

    def register(self, username: Any, password: Any, address: str) -> AuthResult:
        normalized_username, normalized_password = self._validate_credentials(username, password)
        now = self._clock()
        self._consume_auth_attempt(address, now)

        salt = secrets.token_bytes(16)
        password_hash = self._hash_password(normalized_password, salt)
        token = secrets.token_urlsafe(32)
        with self._database.transaction(immediate=True) as unit:
            player_id = unit.create_player(normalized_username, salt, password_hash, now)
            unit.create_session(hash_token(token), player_id, now + SESSION_SECONDS)
            unit.update_asteroid(
                player_id,
                None,
                None,
                None,
                now + self._technologies.next_spawn_delay(),
            )
            player = unit.player_by_id(player_id)
        if player is None:
            raise RuntimeError("Newly created player could not be loaded.")
        return AuthResult(
            player["username"],
            public_game_state(player, self._installations, self._technologies),
            token,
        )

    def login(self, username: Any, password: Any, address: str) -> AuthResult:
        normalized_username, normalized_password = self._validate_credentials(username, password)
        now = self._clock()
        self._consume_auth_attempt(address, now)

        with self._database.transaction() as unit:
            player = unit.player_by_username(normalized_username)
        salt = player["password_salt"] if player else b"\0" * 16
        expected = player["password_hash"] if player else b"\0" * 32
        candidate = self._hash_password(normalized_password, salt)
        if not player or not hmac.compare_digest(candidate, expected):
            raise ServiceError(HTTPStatus.UNAUTHORIZED, "Nom de joueur ou mot de passe incorrect.")

        token = secrets.token_urlsafe(32)
        with self._database.transaction(immediate=True) as unit:
            current_player = unit.player_by_id(player["id"])
            if current_player is None:
                raise ServiceError(HTTPStatus.UNAUTHORIZED, "Nom de joueur ou mot de passe incorrect.")
            unit.create_session(hash_token(token), current_player["id"], now + SESSION_SECONDS)
        return AuthResult(
            player["username"],
            public_game_state(player, self._installations, self._technologies),
            token,
        )

    def logout(self, token: str | None) -> None:
        now = self._clock()
        token_hash = session_token_hash(token)
        with self._database.transaction(immediate=True) as unit:
            player_for_session(unit, token, now)
            unit.delete_session(token_hash)

    def _consume_auth_attempt(self, address: str, now: float) -> None:
        with self._database.transaction(immediate=True) as unit:
            allowed = unit.consume_auth_attempt(address, now, MAX_AUTH_ATTEMPTS_PER_MINUTE)
        if not allowed:
            raise ServiceError(
                HTTPStatus.TOO_MANY_REQUESTS,
                "Trop de tentatives. Réessaie dans une minute.",
            )

    def _validate_credentials(self, username: Any, password: Any) -> tuple[str, str]:
        if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username):
            raise ServiceError(
                HTTPStatus.BAD_REQUEST,
                "Le nom doit contenir de 3 à 32 lettres, chiffres, tirets ou soulignés.",
            )
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise ServiceError(
                HTTPStatus.BAD_REQUEST,
                "Le mot de passe doit contenir de 10 à 128 caractères.",
            )
        return username, password

    def _hash_password(self, password: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, self._password_iterations
        )
