"""Session token helpers shared by account and gameplay services."""

from __future__ import annotations

import hashlib
import re
from http import HTTPStatus
from typing import Any

from backend.services.service_error import ServiceError
from backend.storage.player_unit_of_work import PlayerUnitOfWork


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def session_token_hash(token: str | None) -> bytes:
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{40,64}", token):
        raise ServiceError(HTTPStatus.UNAUTHORIZED, "Connecte-toi pour continuer.")
    return hash_token(token)


def player_for_session(unit: PlayerUnitOfWork, token: str | None, now: float) -> dict[str, Any]:
    player = unit.player_for_session(session_token_hash(token), now)
    if player is None:
        raise ServiceError(HTTPStatus.UNAUTHORIZED, "Session expirée. Reconnecte-toi.")
    return player
