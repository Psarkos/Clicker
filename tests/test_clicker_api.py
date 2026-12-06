import http.cookiejar
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from unittest.mock import patch

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog
from backend.settings import ROOT
from backend.services.account_service import AccountService
from backend.services.clicker_application import ClickerApplication
from backend.services.game_service import GameService
from backend.services.settings import (
    MAX_AUTH_ATTEMPTS_PER_MINUTE,
    MAX_INTERVENTIONS_PER_SECOND,
)
from backend.storage.sqlite_database import SQLiteDatabase
from backend.web.http_server import ClickerHTTPServer


class ClickerAPITests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = SQLiteDatabase(Path(self.temp_dir.name) / "test.sqlite3")
        self.database.initialize()
        self.installations = InstallationCatalog.from_file(
            ROOT / "config" / "installations.json"
        )
        self.technologies = TechnologyCatalog.from_file(
            ROOT / "config" / "technologies.json",
            self.installations,
        )
        self.accounts = AccountService(
            self.database, self.installations, self.technologies, password_iterations=1
        )
        game = GameService(self.database, self.installations, self.technologies)
        self.application = ClickerApplication(
            self.accounts, game, self.installations, self.technologies
        )
        self.httpd = ClickerHTTPServer(("127.0.0.1", 0), self.application)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.httpd.server_port}"
        self.opener = self.new_opener()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        self.temp_dir.cleanup()

    @staticmethod
    def new_opener():
        return build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, path, payload=None, opener=None):
        body = json.dumps(payload or {}).encode()
        request = Request(
            self.origin + path,
            data=body,
            headers={"Content-Type": "application/json", "Origin": self.origin},
        )
        try:
            response = (opener or self.opener).open(request)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def get(self, path, opener=None):
        request = Request(self.origin + path, headers={"Origin": self.origin})
        try:
            response = (opener or self.opener).open(request)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def get_static(self, path):
        with self.opener.open(self.origin + path) as response:
            return response.code, response.headers.get_content_type(), response.read()

    def register(self, username, opener=None):
        return self.request(
            "/api/register",
            {"username": username, "password": "secure-test-password"},
            opener,
        )

    def test_game_and_login_pages_load_separate_assets(self):
        routes = {
            "/": ("text/html", b"/client/js/app.js"),
            "/login": ("text/html", b"/client/js/auth.js"),
            "/details": ("text/html", b"/client/js/details.js"),
            "/client/css/styles.css": ("text/css", b".game-grid"),
            "/client/assets/star-stage-0.svg": ("image/svg+xml", b"<svg"),
            "/client/js/auth_controller.js": ("text/javascript", b"class AuthController"),
            "/client/js/details_view.js": ("text/javascript", b"class DetailsView"),
        }
        for path, (content_type, marker) in routes.items():
            with self.subTest(path=path):
                status, actual_content_type, body = self.get_static(path)
                self.assertEqual(status, 200)
                self.assertEqual(actual_content_type, content_type)
                self.assertIn(marker, body)

    def test_details_api_reports_server_calculated_installation_contributions(self):
        self.register("Alice")
        owned = {item["id"]: 0 for item in self.installations.items}
        owned.update({
            "field_crew": 5,
            "plasma_injectors": 2,
            "stellar_collectors": 4,
        })
        self.update_player(
            "Alice",
            installations_json=json.dumps(owned),
            technologies_json=json.dumps(["focusing_lens", "conversion_gloves"]),
        )

        status, details = self.get("/api/details")
        self.assertEqual(status, 200)

        collector = next(
            item for item in details["installations"] if item["id"] == "stellar_collectors"
        )
        lens = next(item for item in details["technologies"] if item["id"] == "focusing_lens")
        conversion_gloves = next(
            item for item in details["technologies"] if item["id"] == "conversion_gloves"
        )
        self.assertEqual(collector["deployedCount"], 4)
        self.assertEqual(collector["energyPerSecondContribution"], 125)
        self.assertFalse(lens["detailable"])
        self.assertFalse(conversion_gloves["detailable"])
        self.assertNotIn("name", lens)
        self.assertTrue(details["installations"][0]["discovered"])
        self.assertTrue(details["installations"][1]["discovered"])
        self.assertFalse(details["installations"][2]["discovered"])
        self.assertFalse(next(
            item for item in details["technologies"] if item["id"] == "lunar_trajectory_chart"
        )["discovered"])
        self.assertEqual(
            sum(item["energyPerSecondContribution"] for item in details["installations"]),
            details["state"]["energyPerSecond"],
        )
        self.assertEqual(
            1 + sum(
                item["energyPerInterventionContribution"]
                for item in details["installations"]
            ),
            details["state"]["energyPerIntervention"],
        )

        status, error = self.get("/api/details", opener=self.new_opener())
        self.assertEqual(status, 401)
        self.assertIn("Connecte-toi", error["error"])

    def test_configuration_and_details_reveal_technologies_after_unlock(self):
        self.assertEqual(self.get("/api/config", opener=self.new_opener())[0], 401)
        self.register("Alice")
        owned = {item["id"]: 0 for item in self.installations.items}
        owned["field_crew"] = 10
        self.update_player(
            "Alice",
            installations_json=json.dumps(owned),
            technologies_json=json.dumps(["focusing_lens"]),
        )

        config_status, config = self.get("/api/config")
        details_status, details = self.get("/api/details")
        self.assertEqual(config_status, 200)
        self.assertEqual(details_status, 200)

        config_technologies = {item["id"]: item for item in config["technologies"]}
        detail_technologies = {item["id"]: item for item in details["technologies"]}
        self.assertIn("plasma_injectors", config["unlockedInstallations"])
        self.assertTrue(config_technologies["lunar_trajectory_chart"]["detailable"])
        self.assertIn("name", config_technologies["lunar_trajectory_chart"])
        self.assertFalse(config_technologies["focusing_lens"]["detailable"])
        self.assertNotIn("name", config_technologies["focusing_lens"])
        self.assertTrue(detail_technologies["focusing_lens"]["discovered"])
        self.assertFalse(detail_technologies["focusing_lens"]["detailable"])
        self.assertNotIn("description", detail_technologies["focusing_lens"])
        self.assertTrue(details["installations"][2]["discovered"])
        self.assertFalse(details["installations"][3]["discovered"])

    def test_recovery_hides_technology_until_related_installation_unlocks(self):
        self.register("Alice")
        now = time.time()
        self.update_player("Alice", asteroid_ready_at=now)
        lens = next(
            item for item in self.technologies.items if item["id"] == "focusing_lens"
        )

        with (
            patch.object(self.application.game, "_clock", return_value=now),
            patch("backend.services.game_service.secrets.choice", return_value=lens),
        ):
            _, appearance = self.get("/api/asteroid")
            status, claim = self.request(
                "/api/technology/recover",
                {"asteroidId": appearance["asteroid"]["id"]},
            )

        self.assertEqual(status, 200)
        self.assertEqual(claim["technology"], {"id": "focusing_lens", "detailable": False})
        self.assertIn("focusing_lens", claim["state"]["technologies"])

    def update_player(self, username, **values):
        allowed_columns = {
            "credits",
            "installations_json",
            "technologies_json",
            "asteroid_ready_at",
            "asteroid_id",
            "asteroid_started_at",
            "asteroid_expires_at",
            "last_update",
        }
        if not values.keys() <= allowed_columns:
            raise AssertionError("Test attempted to update an unexpected player field.")
        assignments = ", ".join(f"{column} = ?" for column in values)
        connection = self.database.connect()
        try:
            with connection:
                connection.execute(
                    f"UPDATE players SET {assignments} WHERE username = ?",
                    (*values.values(), username),
                )
        finally:
            connection.close()

    def test_client_cannot_grant_credits_with_intervention_payload(self):
        self.assertEqual(self.register("Alice")[0], 200)

        status, result = self.request("/api/intervene", {"credits": 1_000_000_000})

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["credits"], 1)
        self.assertEqual(result["state"]["totalEnergySupplied"], 1)
        self.assertEqual(result["state"]["interventions"], 1)

    def test_locked_installation_is_rejected_even_when_player_has_enough_credits(self):
        self.register("Alice")
        self.update_player("Alice", credits=1000)

        status, result = self.request(
            "/api/deploy", {"installationId": "plasma_injectors"}
        )

        self.assertEqual(status, 403)
        self.assertIn("verrouillée", result["error"])
        state_status, state = self.get("/api/state")
        self.assertEqual(state_status, 200)
        self.assertEqual(state["state"]["installations"]["plasma_injectors"], 0)
        self.assertEqual(state["state"]["credits"], 1000)

    def test_progress_is_isolated_between_accounts(self):
        self.register("Alice")
        self.request("/api/intervene")
        second_opener = self.new_opener()
        status, bob = self.register("Bobby", second_opener)

        self.assertEqual(status, 200)
        self.assertEqual(bob["state"]["credits"], 0)
        status, alice = self.get("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(alice["state"]["credits"], 1)

    def test_progress_survives_logout_and_login(self):
        self.register("Alice")
        self.request("/api/intervene")
        self.request("/api/logout")
        second_opener = self.new_opener()

        status, result = self.request(
            "/api/login",
            {"username": "alice", "password": "secure-test-password"},
            second_opener,
        )

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["credits"], 1)

    def test_state_poll_projects_offline_production_without_writing(self):
        self.register("Alice")
        previous_update = time.time() - 60
        owned = {item["id"]: 0 for item in self.installations.items}
        owned["plasma_injectors"] = 2
        self.update_player(
            "Alice",
            installations_json=json.dumps(owned),
        )
        connection = self.database.connect()
        try:
            with connection:
                connection.execute(
                    "UPDATE players SET last_update = ?, revision = 7 WHERE username = 'Alice'",
                    (previous_update,),
                )
        finally:
            connection.close()

        with patch.object(self.application.game, "_clock", return_value=previous_update + 60):
            status, result = self.get("/api/state")

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["credits"], 120)
        self.assertEqual(result["state"]["revision"], 7)
        connection = self.database.connect()
        try:
            player = connection.execute(
                "SELECT credits, revision, last_update FROM players WHERE username = 'Alice'"
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(player["credits"], 0)
        self.assertEqual(player["revision"], 7)
        self.assertEqual(player["last_update"], previous_update)

    def test_interventions_are_rate_limited_by_server(self):
        self.register("Alice")
        fixed_now = time.time()
        with patch.object(self.application.game, "_clock", return_value=fixed_now):
            for _ in range(MAX_INTERVENTIONS_PER_SECOND):
                status, _ = self.request("/api/intervene")
                self.assertEqual(status, 200)
            status, result = self.request("/api/intervene")

        self.assertEqual(status, 429)
        self.assertIn("Trop d’interventions", result["error"])

    def test_failed_logins_are_rate_limited(self):
        fixed_now = time.time()
        with patch.object(self.accounts, "_clock", return_value=fixed_now):
            self.assertEqual(self.register("Alice")[0], 200)
            for _ in range(MAX_AUTH_ATTEMPTS_PER_MINUTE - 1):
                status, _ = self.request(
                    "/api/login",
                    {"username": "Alice", "password": "incorrect-password"},
                )
                self.assertEqual(status, 401)
            status, result = self.request(
                "/api/login",
                {"username": "Alice", "password": "incorrect-password"},
            )

        self.assertEqual(status, 429)
        self.assertIn("tentatives", result["error"])

    def test_server_accepts_deployment_when_unlocked_and_affordable(self):
        self.register("Alice")
        self.update_player(
            "Alice",
            credits=100,
            installations_json=json.dumps(
                {
                    "field_crew": 10,
                    "plasma_injectors": 0,
                    "revival_drones": 0,
                    "stellar_collectors": 0,
                }
            ),
        )

        status, result = self.request(
            "/api/deploy", {"installationId": "plasma_injectors"}
        )

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["installations"]["plasma_injectors"], 1)
        self.assertEqual(result["state"]["credits"], 50)
        self.assertEqual(result["state"]["energyPerSecond"], 1)

    def test_asteroid_recovery_unlocks_one_unique_technology(self):
        self.register("Alice")
        now = time.time()
        discovered = []
        first_asteroid_id = None

        with patch.object(self.application.game, "_clock", return_value=now):
            for _ in self.technologies.items:
                self.update_player("Alice", asteroid_ready_at=now)
                status, appearance = self.get("/api/asteroid")
                self.assertEqual(status, 200)
                self.assertIsNotNone(appearance["asteroid"])
                asteroid_id = appearance["asteroid"]["id"]
                if first_asteroid_id is None:
                    first_asteroid_id = asteroid_id
                status, claim = self.request(
                    "/api/technology/recover",
                    {"asteroidId": asteroid_id},
                )
                self.assertEqual(status, 200)
                technology_id = claim["technology"]["id"]
                self.assertNotIn(technology_id, discovered)
                discovered.append(technology_id)
                self.assertEqual(claim["state"]["technologies"], discovered)

            _, complete = self.get("/api/asteroid")
            status, duplicate = self.request(
                "/api/technology/recover",
                {"asteroidId": first_asteroid_id},
            )

        self.assertEqual(status, 409)
        self.assertEqual(len(discovered), len(self.technologies.items))
        self.assertTrue(complete["complete"])
        self.assertIn("n’est plus disponible", duplicate["error"])

    def test_asteroid_claim_cannot_be_forged_or_used_after_expiry(self):
        self.register("Alice")
        now = time.time()
        self.update_player("Alice", asteroid_ready_at=now)

        with patch.object(self.application.game, "_clock", return_value=now):
            status, _ = self.request(
                "/api/technology/recover", {"asteroidId": "a" * 32}
            )
        self.assertEqual(status, 409)

        with patch.object(self.application.game, "_clock", return_value=now):
            _, appearance = self.get("/api/asteroid")
        asteroid_id = appearance["asteroid"]["id"]
        expired_at = appearance["asteroid"]["expiresAt"] + 1
        with patch.object(self.application.game, "_clock", return_value=expired_at):
            status, result = self.request(
                "/api/technology/recover",
                {"asteroidId": asteroid_id},
            )

        self.assertEqual(status, 409)
        self.assertIn("n’est plus disponible", result["error"])

    def test_technologies_boost_server_calculated_energy_output(self):
        self.register("Alice")
        now = time.time()
        owned = {item["id"]: 0 for item in self.installations.items}
        owned.update({
            "field_crew": 2,
            "plasma_injectors": 3,
            "stellar_collectors": 2,
        })
        self.update_player(
            "Alice",
            installations_json=json.dumps(owned),
            technologies_json=json.dumps(["focusing_lens", "conversion_gloves"]),
            last_update=now,
        )

        with patch.object(self.application.game, "_clock", return_value=now):
            status, state = self.get("/api/state")
            intervention_status, intervention = self.request("/api/intervene")

        self.assertEqual(status, 200)
        self.assertEqual(state["state"]["energyPerSecond"], 65.5)
        self.assertEqual(state["state"]["energyPerIntervention"], 8)
        self.assertEqual(intervention_status, 200)
        self.assertEqual(intervention["state"]["credits"], 8)


if __name__ == "__main__":
    unittest.main()
