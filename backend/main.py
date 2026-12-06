#!/usr/bin/env python3
"""Backend process setup and command-line entry point."""

from __future__ import annotations

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog
from backend.services.clicker_application import ClickerApplication
from backend.settings import DATABASE_PATH, ROOT
from backend.storage.sqlite_database import SQLiteDatabase
from backend.web.http_server import ClickerHTTPServer


def create_application() -> tuple[SQLiteDatabase, ClickerApplication]:
    installations = InstallationCatalog.from_file(ROOT / "config" / "installations.json")
    technologies = TechnologyCatalog.from_file(
        ROOT / "config" / "technologies.json", installations
    )
    database = SQLiteDatabase(DATABASE_PATH)
    database.initialize()
    return database, ClickerApplication.create(database, installations, technologies)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Lance AstreVive Énergies.")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d’écoute (défaut : 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port HTTP (défaut : 8000)")
    args = parser.parse_args()

    _, application = create_application()
    httpd = ClickerHTTPServer((args.host, args.port), application)
    print(f"Jeu disponible sur http://{args.host}:{args.port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
