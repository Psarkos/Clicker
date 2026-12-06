"""HTTP routes and static asset delivery."""

from __future__ import annotations

import json
import sqlite3
import traceback
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from backend.services.clicker_application import ClickerApplication
from backend.services.service_error import ServiceError
from backend.settings import COOKIE_SECURE, MAX_REQUEST_BYTES, ROOT


STATIC_FILES = {
    "/": ("client/index.html", "text/html; charset=utf-8"),
    "/login": ("client/login.html", "text/html; charset=utf-8"),
    "/details": ("client/details.html", "text/html; charset=utf-8"),
    "/client/css/styles.css": ("client/css/styles.css", "text/css; charset=utf-8"),
    "/client/js/app.js": ("client/js/app.js", "text/javascript; charset=utf-8"),
    "/client/js/details.js": ("client/js/details.js", "text/javascript; charset=utf-8"),
    "/client/js/details_controller.js": ("client/js/details_controller.js", "text/javascript; charset=utf-8"),
    "/client/js/details_view.js": ("client/js/details_view.js", "text/javascript; charset=utf-8"),
    "/client/js/auth.js": ("client/js/auth.js", "text/javascript; charset=utf-8"),
    "/client/js/auth_controller.js": ("client/js/auth_controller.js", "text/javascript; charset=utf-8"),
    "/client/js/api_client.js": ("client/js/api_client.js", "text/javascript; charset=utf-8"),
    "/client/js/game_view.js": ("client/js/game_view.js", "text/javascript; charset=utf-8"),
    "/client/js/game_controller.js": ("client/js/game_controller.js", "text/javascript; charset=utf-8"),
}


class ClickerHandler(BaseHTTPRequestHandler):
    server_version = "AstreVive/1.0"
    asset_directory = (ROOT / "client" / "assets").resolve()

    @property
    def application(self) -> ClickerApplication:
        return self.server.application

    def log_message(self, format_string: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format_string % args}")

    def send_json(
        self,
        status: HTTPStatus,
        payload: dict[str, Any],
        cookie: str | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_service_error(self, error: ServiceError) -> None:
        self.send_json(error.status, {"error": str(error)})

    def read_json(self) -> dict[str, Any]:
        content_type = self.headers.get_content_type()
        if content_type != "application/json":
            raise ServiceError(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                "Le corps doit être au format JSON.",
            )
        length = self.headers.get("Content-Length")
        if not length or not length.isdecimal() or int(length) > MAX_REQUEST_BYTES:
            raise ServiceError(HTTPStatus.BAD_REQUEST, "Requête invalide.")
        try:
            payload = json.loads(self.rfile.read(int(length)))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ServiceError(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.") from None
        if not isinstance(payload, dict):
            raise ServiceError(HTTPStatus.BAD_REQUEST, "Objet JSON attendu.")
        return payload

    def verify_origin(self) -> None:
        origin = self.headers.get("Origin")
        parsed = urlsplit(origin or "")
        host = self.headers.get("Host", "")
        if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != host.lower():
            raise ServiceError(HTTPStatus.FORBIDDEN, "Origine de requête refusée.")

    def session_token(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        morsel = cookie.get("session")
        return morsel.value if morsel else None

    @staticmethod
    def session_cookie(token: str, max_age: int) -> str:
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

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            self.send_static(*STATIC_FILES[path])
            return
        if path.startswith("/client/assets/"):
            self.send_asset(path)
            return
        if path == "/api/config":
            self._handle_config()
            return
        if path == "/api/state":
            self._handle_state()
            return
        if path == "/api/details":
            self._handle_details()
            return
        if path == "/api/asteroid":
            self._handle_asteroid()
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Route introuvable."})

    def _handle_config(self) -> None:
        try:
            result = self.application.game.configuration(self.session_token())
            self.send_json(HTTPStatus.OK, result)
        except ServiceError as error:
            self.send_service_error(error)
        except sqlite3.Error:
            self.log_error("Database error while loading game configuration")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erreur de stockage."})
        except (ValueError, KeyError):
            self.log_error("Invalid stored game configuration state")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "État de partie invalide."})

    def _handle_state(self) -> None:
        try:
            result = self.application.game.state(self.session_token())
            self.send_json(
                HTTPStatus.OK,
                {"username": result.username, "state": result.state},
            )
        except ServiceError as error:
            self.send_service_error(error)
        except sqlite3.Error:
            self.log_error("Database error while loading player state")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erreur de stockage."})
        except (ValueError, KeyError):
            self.log_error("Invalid stored player state")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "État de partie invalide."})

    def _handle_details(self) -> None:
        try:
            result = self.application.game.details(self.session_token())
            self.send_json(HTTPStatus.OK, result)
        except ServiceError as error:
            self.send_service_error(error)
        except sqlite3.Error:
            self.log_error("Database error while loading player details")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erreur de stockage."})
        except (ValueError, KeyError):
            self.log_error("Invalid stored player details")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "État de partie invalide."})

    def _handle_asteroid(self) -> None:
        try:
            result = self.application.game.asteroid(self.session_token())
            self.send_json(HTTPStatus.OK, result)
        except ServiceError as error:
            self.send_service_error(error)
        except sqlite3.Error:
            self.log_error("Database error while checking asteroid")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erreur de stockage."})
        except (ValueError, KeyError):
            self.log_error("Invalid stored asteroid state")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "État de partie invalide."})

    def send_static(self, filename: str, content_type: str) -> None:
        self.send_static_path(ROOT / filename, content_type)

    def send_asset(self, request_path: str) -> None:
        asset_path = (ROOT / request_path.lstrip("/")).resolve()
        if (
            asset_path.suffix != ".svg"
            or not asset_path.is_relative_to(self.asset_directory)
        ):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Fichier introuvable."})
            return
        self.send_static_path(asset_path, "image/svg+xml")

    def send_static_path(self, path: Path, content_type: str) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Fichier introuvable."})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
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
                self._handle_auth(path, payload)
            elif path == "/api/logout":
                self._handle_logout()
            elif path == "/api/technology/recover":
                result = self.application.game.recover_technology(
                    self.session_token(),
                    payload.get("asteroidId"),
                )
                self.send_json(HTTPStatus.OK, result)
            elif path in ("/api/intervene", "/api/deploy", "/api/reset"):
                action = path.removeprefix("/api/")
                state = self.application.game.action(self.session_token(), action, payload)
                self.send_json(HTTPStatus.OK, {"state": state})
            else:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Route introuvable."})
        except ServiceError as error:
            self.send_service_error(error)
        except sqlite3.IntegrityError:
            self.send_json(HTTPStatus.CONFLICT, {"error": "Ce nom de joueur est déjà utilisé."})
        except sqlite3.Error:
            self.log_error("Database error while processing request")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Erreur de stockage."})
        except (ValueError, KeyError):
            self.log_error("Invalid stored player state")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "État de partie invalide."})

    def _handle_auth(self, path: str, payload: dict[str, Any]) -> None:
        authenticate = (
            self.application.accounts.register
            if path == "/api/register"
            else self.application.accounts.login
        )
        result = authenticate(
            payload.get("username"),
            payload.get("password"),
            self.client_address[0],
        )
        self.send_json(
            HTTPStatus.OK,
            {"username": result.username, "state": result.state},
            self.session_cookie(result.token, 30 * 24 * 60 * 60),
        )

    def _handle_logout(self) -> None:
        self.application.accounts.logout(self.session_token())
        self.send_json(HTTPStatus.OK, {"ok": True}, self.session_cookie("", 0))

    def log_error(self, message: str) -> None:
        print(f"{message}:\n{traceback.format_exc()}")
